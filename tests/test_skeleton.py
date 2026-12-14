from __future__ import annotations
import hashlib, json
from pathlib import Path
from fastapi.testclient import TestClient
from harborflow.app import create_app

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

def test_customer_data_sha256_integrity() -> None:
    manifest = json.loads((DATA_DIR / "SHA256SUMS.json").read_text(encoding="utf-8"))
    entries = manifest.get("files", manifest)
    for rel_name, info in entries.items():
        target = DATA_DIR / rel_name
        assert target.exists(), f"Missing {rel_name}"
        raw = target.read_bytes()
        expected_hash = info["sha256"] if isinstance(info, dict) else info
        assert hashlib.sha256(raw).hexdigest() == expected_hash, f"SHA256 mismatch for {rel_name}"
        if isinstance(info, dict) and "bytes" in info:
            assert len(raw) == info["bytes"], f"Byte length mismatch for {rel_name}"

def test_health_and_empty_endpoints() -> None:
    client = TestClient(create_app())
    assert client.get("/health").json() == {"status": "ok", "rule_version": "HF-V1"}
    assert client.post("/api/v1/import/orders", json={"orders": []}).json() == {"accepted": 0, "duplicates": 0, "rejected": []}
    assert client.post("/api/v1/import/events", json={"events": []}).json() == {"accepted": 0, "duplicates": 0, "rejected": []}
    assert client.get("/api/v1/orders", params={"customer_id": "NORD"}).json() == {"customer_id": "NORD", "orders": []}
    assert client.get("/api/v1/exceptions", params={"customer_id": "NORD"}).json() == {"customer_id": "NORD", "rule_version": "HF-V1", "exceptions": []}
