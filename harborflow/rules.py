from __future__ import annotations

from datetime import datetime
from typing import Any

RULE_VERSION = "HF-V1"

ALLOWED_PRIORITIES = {"standard", "express"}
ALLOWED_STATUSES = {"PICKED_UP", "IN_TRANSIT", "DELAYED", "DELIVERED", "CANCELLED"}
TERMINAL_STATUSES = {"DELIVERED", "CANCELLED"}


def parse_utc_timestamp(value: Any) -> datetime:
    """Parse strict UTC timestamp 'YYYY-MM-DDTHH:MM:SSZ' into timezone-aware UTC datetime.

    Raises ValueError if value is not a strict UTC ISO-8601 string ending in 'Z'.
    """
    raise NotImplementedError("HF-V1 rules not implemented yet")


def validate_order_record(record: Any) -> tuple[bool, str | None]:
    """Validate a single order dict for POST /api/v1/import/orders.

    Required string fields (non-empty, trimmed):
      - customer_id, order_id, carrier, destination
      - priority in {'standard', 'express'} (else error code 'invalid_priority')
      - planned_delivery_at strict UTC 'YYYY-MM-DDTHH:MM:SSZ' (else 'invalid_timestamp')
    Any other structural/type/whitespace error returns (False, 'invalid_record').
    Returns (True, None) when valid.
    """
    raise NotImplementedError("HF-V1 rules not implemented yet")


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
    raise NotImplementedError("HF-V1 rules not implemented yet")


def compute_order_state(order: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute effective status and latest_eta for an order from its deduplicated events.

    - Effective event is chosen by maximum (event_time, event_id), regardless of import order.
    - Before any event, current_status is 'PLANNED'.
    - latest_eta comes from the effective event's eta if non-null, otherwise falls back to planned_delivery_at.
    Returns dict containing all order fields plus 'current_status' and 'latest_eta'.
    """
    raise NotImplementedError("HF-V1 rules not implemented yet")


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
    raise NotImplementedError("HF-V1 rules not implemented yet")
