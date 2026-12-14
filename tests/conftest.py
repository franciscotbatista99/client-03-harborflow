"""Shared fixtures for the HarborFlow product tests (S9, written BEFORE the Factory run).

The tests only use the public HTTP API contract (contracts/API_CONTRACT.md) through FastAPI's
TestClient, so they do not depend on internal module names of the rules module.

App location: environment variable HARBORFLOW_APP ("module:factory"), default "harborflow.app:create_app".
The factory must return a NEW app with an EMPTY store on every call (fresh state per test).
Expected values come only from the customer file data/public_expected_HF_V1.json – never from agent output.
"""

from __future__ import annotations

import csv
import importlib
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
APP_SPEC = os.environ.get("HARBORFLOW_APP", "harborflow.app:create_app")


def load_orders() -> list[dict]:
    with (DATA / "harborflow_orders.csv").open(encoding="utf-8", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def load_jsonl(name: str) -> list[dict]:
    lines = (DATA / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def load_expected() -> dict:
    return json.loads((DATA / "public_expected_HF_V1.json").read_text(encoding="utf-8"))


ORDERS = load_orders()
EVENTS = load_jsonl("carrier_events.jsonl")
INVALID_EVENTS = load_jsonl("invalid_events.jsonl")
EXPECTED = load_expected()
CUSTOMERS = sorted(EXPECTED["by_customer"])


def _make_app():
    module_name, _, attr = APP_SPEC.partition(":")
    factory = getattr(importlib.import_module(module_name), attr or "create_app")
    return factory()


@pytest.fixture
def client() -> TestClient:
    """Fresh app with an empty store."""
    # raise_server_exceptions=False: a not-yet-implemented rule shows up as a failed test (HTTP 500), not as an error
    with TestClient(_make_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def loaded(client: TestClient) -> TestClient:
    """Fresh app with all 30 orders and all 35 event lines imported in file order."""
    client.post("/api/v1/import/orders", json={"orders": ORDERS})
    client.post("/api/v1/import/events", json={"events": EVENTS})
    return client  # import results are asserted in the HF-AC02/03 tests


def get_orders(client: TestClient, customer: str) -> dict:
    r = client.get("/api/v1/orders", params={"customer_id": customer})
    assert r.status_code == 200, r.text
    return r.json()


def get_exceptions(client: TestClient, customer: str) -> dict:
    r = client.get("/api/v1/exceptions", params={"customer_id": customer})
    assert r.status_code == 200, r.text
    return r.json()


def order_by_id(client: TestClient, customer: str, order_id: str) -> dict:
    found = [o for o in get_orders(client, customer)["orders"] if o["order_id"] == order_id]
    assert len(found) == 1, f"{order_id} not exactly once in {customer}"
    return found[0]


def exception_by_id(client: TestClient, customer: str, order_id: str) -> dict | None:
    found = [e for e in get_exceptions(client, customer)["exceptions"] if e["order_id"] == order_id]
    assert len(found) <= 1, f"{order_id} listed more than once"
    return found[0] if found else None


def subset(actual: dict, expected: dict) -> dict:
    """Compare only the contract fields (extra harmless fields are allowed by the contract)."""
    return {k: actual.get(k) for k in expected}
