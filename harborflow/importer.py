from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from typing import Any

ORDER_FIELDS = (
    "customer_id",
    "order_id",
    "carrier",
    "destination",
    "priority",
    "planned_delivery_at",
)

EVENT_FIELDS = (
    "customer_id",
    "order_id",
    "event_id",
    "event_time",
    "status",
    "eta",
    "note",
)


def compute_sha256(file_path: str) -> str:
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_checksums(data_dir: str, checksum_file: str | None = None) -> None:
    manifest_path = checksum_file or os.path.join(data_dir, "SHA256SUMS.json")
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"Checksum file not found: {manifest_path}")

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    expected_hashes: dict[str, str] = manifest.get("files", manifest)

    for rel_name, expected_digest in expected_hashes.items():
        if not isinstance(expected_digest, str):
            continue
        target = os.path.join(data_dir, rel_name)
        if not os.path.isfile(target):
            raise FileNotFoundError(f"Listed fixture missing: {target}")
        actual_digest = compute_sha256(target)
        if actual_digest.lower() != expected_digest.lower():
            raise ValueError(
                f"SHA-256 mismatch for {rel_name}: expected {expected_digest}, got {actual_digest}"
            )


def parse_orders_csv_text(text: str) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(text, newline=""))
    for row in reader:
        orders.append(
            {
                field: row[field].strip() if row.get(field) is not None else ""
                for field in ORDER_FIELDS
            }
        )
    return orders


def parse_orders_csv(csv_path: str) -> list[dict[str, Any]]:
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        return parse_orders_csv_text(f.read())


def parse_events_jsonl_text(text: str) -> list[Any]:
    events: list[Any] = []
    for line_num, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            events.append({"_raw_invalid_json": stripped, "_line": line_num, "_error": str(exc)})
            continue

        if not isinstance(parsed, dict):
            events.append(parsed)
            continue

        record: dict[str, Any] = {f: parsed[f] for f in EVENT_FIELDS if f in parsed}
        for key, val in parsed.items():
            if key not in record:
                record[key] = val
        events.append(record)
    return events


def parse_events_jsonl(jsonl_path: str) -> tuple[str, list[Any]]:
    with open(jsonl_path, "r", encoding="utf-8") as f:
        return os.path.basename(jsonl_path), parse_events_jsonl_text(f.read())


def resolve_seed_files(seed_dir: str) -> tuple[str | None, list[str]]:
    orders_file = os.path.join(seed_dir, "harborflow_orders.csv")
    events_file = os.path.join(seed_dir, "carrier_events.jsonl")
    return (
        orders_file if os.path.isfile(orders_file) else None,
        [events_file] if os.path.isfile(events_file) else [],
    )