from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

RULE_VERSION = "HF-V1"

ALLOWED_PRIORITIES = {"standard", "express"}
ALLOWED_STATUSES = {"PICKED_UP", "IN_TRANSIT", "DELAYED", "DELIVERED", "CANCELLED"}
TERMINAL_STATUSES = {"DELIVERED", "CANCELLED"}

_STRICT_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _is_non_empty_trimmed_str(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != "" and value == value.strip()


def parse_utc_timestamp(value: Any) -> datetime:
    """Parse strict UTC timestamp 'YYYY-MM-DDTHH:MM:SSZ' into timezone-aware UTC datetime.

    Raises ValueError if value is not a strict UTC ISO-8601 string ending in 'Z'.
    """
    if not isinstance(value, str) or not _STRICT_UTC_RE.match(value):
        raise ValueError(f"Invalid strict UTC timestamp: {value!r}")
    dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    return dt.replace(tzinfo=timezone.utc)


def validate_order_record(record: Any) -> tuple[bool, str | None]:
    """Validate a single order dict for POST /api/v1/import/orders.

    Required string fields (non-empty, trimmed):
- customer_id, order_id, carrier, destination
- priority in {'standard', 'express'} (else error code 'invalid_priority')
- planned_delivery_at strict UTC 'YYYY-MM-DDTHH:MM:SSZ' (else 'invalid_timestamp')
    Any other structural/type/whitespace error returns (False, 'invalid_record').
    Returns (True, None) when valid.
    """
    if not isinstance(record, dict):
        return False, "invalid_record"

    for field in ("customer_id", "order_id", "carrier", "destination"):
        if not _is_non_empty_trimmed_str(record.get(field)):
            return False, "invalid_record"

    priority = record.get("priority")
    if not isinstance(priority, str) or priority != priority.strip():
        return False, "invalid_record"
    if priority not in ALLOWED_PRIORITIES:
        return False, "invalid_priority"

    planned_delivery_at = record.get("planned_delivery_at")
    if not isinstance(planned_delivery_at, str) or planned_delivery_at != planned_delivery_at.strip():
        return False, "invalid_record"
    try:
        parse_utc_timestamp(planned_delivery_at)
    except ValueError:
        return False, "invalid_timestamp"

    return True, None


def validate_event_record(record: Any) -> tuple[bool, str | None]:
    """Validate a single event dict for POST /api/v1/import/events.

    Required string fields (non-empty, trimmed):
- customer_id, order_id, event_id
- event_time strict UTC 'YYYY-MM-DDTHH:MM:SSZ' (else 'invalid_timestamp')
- status in ALLOWED_STATUSES (else 'invalid_status')
    Optional fields:
- eta: None or strict UTC 'YYYY-MM-DDTHH:MM:SSZ' (else 'invalid_timestamp')
- note: optional str with len <= 2000 (else 'invalid_record'); treated strictly as literal data.
    Returns (True, None) when valid.
    """
    if not isinstance(record, dict):
        return False, "invalid_record"

    for field in ("customer_id", "order_id", "event_id"):
        if not _is_non_empty_trimmed_str(record.get(field)):
            return False, "invalid_record"

    event_time = record.get("event_time")
    if not isinstance(event_time, str) or event_time != event_time.strip():
        return False, "invalid_record"
    try:
        parse_utc_timestamp(event_time)
    except ValueError:
        return False, "invalid_timestamp"

    status = record.get("status")
    if not isinstance(status, str) or status != status.strip():
        return False, "invalid_record"
    if status not in ALLOWED_STATUSES:
        return False, "invalid_status"

    if "eta" in record and record["eta"] is not None:
        eta = record["eta"]
        if not isinstance(eta, str) or eta != eta.strip():
            return False, "invalid_record"
        try:
            parse_utc_timestamp(eta)
        except ValueError:
            return False, "invalid_timestamp"

    if "note" in record and record["note"] is not None:
        note = record["note"]
        if not isinstance(note, str) or len(note) > 2000:
            return False, "invalid_record"

    return True, None


def compute_order_state(order: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute effective status and latest_eta for an order from its deduplicated events.

- Effective event is chosen by maximum (event_time, event_id), regardless of import order.
- Before any event, current_status is 'PLANNED'.
- latest_eta comes from the effective event's eta if non-null, otherwise falls back to planned_delivery_at.
    Returns dict containing all order fields plus 'current_status' and 'latest_eta'.
    """
    state = dict(order)
    planned_eta = order["planned_delivery_at"]

    if not events:
        state["current_status"] = "PLANNED"
        state["latest_eta"] = planned_eta
        return state

    def _sort_key(ev: dict[str, Any]) -> tuple[datetime, str]:
        return (parse_utc_timestamp(ev["event_time"]), str(ev["event_id"]))

    effective = max(events, key=_sort_key)
    state["current_status"] = effective["status"]
    eta_val = effective.get("eta")
    state["latest_eta"] = eta_val if eta_val is not None else planned_eta
    return state


def evaluate_exception(order_state: dict[str, Any]) -> dict[str, Any] | None:
    """Evaluate HF-V1 exception rule for a computed order state.

- If current_status in {'DELIVERED', 'CANCELLED'}, return None.
- delay_minutes = max(0, int((latest_eta - planned_delivery_at).total_seconds() // 60)).
- delay_minutes < 30: return None.
- 30 <= delay_minutes <= 89: severity='warning', proposed_action='request_update'.
- delay_minutes >= 90: severity='critical', proposed_action='notify_customer'.
- priority does not alter thresholds.
    Returns order_state merged with delay_minutes, severity, proposed_action, rule_version=RULE_VERSION.
    """
    current_status = order_state.get("current_status")
    if current_status in TERMINAL_STATUSES:
        return None

    planned_dt = parse_utc_timestamp(order_state["planned_delivery_at"])
    latest_dt = parse_utc_timestamp(order_state["latest_eta"])
    delay_minutes = max(0, int((latest_dt - planned_dt).total_seconds() // 60))

    if delay_minutes < 30:
        return None

    if delay_minutes <= 89:
        severity = "warning"
        proposed_action = "request_update"
    else:
        severity = "critical"
        proposed_action = "notify_customer"

    result = dict(order_state)
    result["delay_minutes"] = delay_minutes
    result["severity"] = severity
    result["proposed_action"] = proposed_action
    result["rule_version"] = RULE_VERSION
    return result