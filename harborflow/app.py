from __future__ import annotations
from typing import Any
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from harborflow import rules
from harborflow.storage import HarborFlowStore

class OrdersImportRequest(BaseModel):
    orders: list[Any]

class EventsImportRequest(BaseModel):
    events: list[Any]

class DecisionRequest(BaseModel):
    customer_id: str = Field(..., min_length=1)
    order_id: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    reviewer: str = Field(..., min_length=1)
    decision: str = Field(..., pattern="^(approved|rejected)$")
    reason: str = Field(..., min_length=1)

def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="HarborFlow Exception Management", version="1.0.0")
    store = HarborFlowStore(db_path=db_path)
    app.state.store = store

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "rule_version": rules.RULE_VERSION}

    @app.post("/api/v1/import/orders")
    def import_orders(payload: OrdersImportRequest) -> dict[str, Any]:
        accepted, duplicates, rejected = 0, 0, []
        for idx, item in enumerate(payload.orders):
            ok, err_code = rules.validate_order_record(item)
            if not ok:
                rejected.append({"index": idx, "code": err_code or "invalid_record"})
                continue
            outcome = store.upsert_order(item)
            if outcome == "accepted":
                accepted += 1
            elif outcome == "duplicate":
                duplicates += 1
            else:
                rejected.append({"index": idx, "code": outcome})
        return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected}

    @app.post("/api/v1/import/events")
    def import_events(payload: EventsImportRequest) -> dict[str, Any]:
        accepted, duplicates, rejected = 0, 0, []
        for idx, item in enumerate(payload.events):
            ok, err_code = rules.validate_event_record(item)
            if not ok:
                rejected.append({"index": idx, "code": err_code or "invalid_record"})
                continue
            outcome = store.upsert_event(item)
            if outcome == "accepted":
                accepted += 1
            elif outcome == "duplicate":
                duplicates += 1
            else:
                rejected.append({"index": idx, "code": outcome})
        return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected}

    @app.get("/api/v1/orders")
    def get_orders(customer_id: str = Query(..., min_length=1)) -> dict[str, Any]:
        states = [
            rules.compute_order_state(o, store.list_events_for_order(customer_id, o["order_id"]))
            for o in store.list_orders(customer_id)
        ]
        return {"customer_id": customer_id, "orders": states}

    @app.get("/api/v1/exceptions")
    def get_exceptions(customer_id: str = Query(..., min_length=1)) -> dict[str, Any]:
        exceptions = []
        for o in store.list_orders(customer_id):
            state = rules.compute_order_state(o, store.list_events_for_order(customer_id, o["order_id"]))
            exc = rules.evaluate_exception(state)
            if exc is not None:
                exceptions.append(exc)
        return {"customer_id": customer_id, "rule_version": rules.RULE_VERSION, "exceptions": exceptions}

    @app.post("/api/v1/decisions")
    def post_decision(payload: DecisionRequest) -> dict[str, Any]:
        if not payload.reviewer.strip() or not payload.reason.strip():
            raise HTTPException(status_code=422, detail="reviewer and reason must be non-empty")
        target = next((o for o in store.list_orders(payload.customer_id) if o["order_id"] == payload.order_id), None)
        if target is None:
            raise HTTPException(status_code=409, detail="Order not found")
        exc = rules.evaluate_exception(rules.compute_order_state(target, store.list_events_for_order(payload.customer_id, payload.order_id)))
        if exc is None or exc.get("proposed_action") != payload.action:
            raise HTTPException(status_code=409, detail="No matching active exception")
        return store.record_decision(payload.customer_id, payload.order_id, payload.action, payload.reviewer, payload.decision, payload.reason)

    @app.get("/api/v1/audit")
    def get_audit(customer_id: str = Query(..., min_length=1)) -> dict[str, Any]:
        return {"customer_id": customer_id, "decisions": store.list_audit(customer_id)}

    return app

app = create_app()
