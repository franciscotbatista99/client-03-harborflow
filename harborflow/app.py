from __future__ import annotations
from typing import Any
from fastapi import FastAPI, HTTPException, Query, File, UploadFile
from pydantic import BaseModel, Field
from harborflow import rules, importer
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

def create_app(
    db_path: str | None = None,
    seed_dir: str | None = None,
    verify_seed_checksums: bool = True,
) -> FastAPI:
    app = FastAPI(title="HarborFlow Exception Management", version="1.0.0")
    store = HarborFlowStore(db_path=db_path)
    app.state.store = store

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "rule_version": rules.RULE_VERSION}

    @app.post("/api/v1/import/orders/file")
    async def import_orders_file(file: UploadFile = File(...)) -> dict[str, Any]:
        try:
            text = (await file.read()).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="CSV file must be valid UTF-8") from exc
        orders = importer.parse_orders_csv_text(text)
        return import_orders(OrdersImportRequest(orders=orders))

    @app.post("/api/v1/import/events/file")
    async def import_events_file(file: UploadFile = File(...)) -> dict[str, Any]:
        try:
            text = (await file.read()).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="JSONL file must be valid UTF-8") from exc
        events = importer.parse_events_jsonl_text(text)
        return import_events(EventsImportRequest(events=events))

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

    def import_files(
        orders_path: str | None = None,
        events_paths: list[str] | None = None,
        verify_dir: str | None = None,
    ) -> dict[str, Any]:
        if verify_dir is not None:
            importer.verify_checksums(verify_dir)
        summary: dict[str, Any] = {}
        if orders_path is not None:
            orders = importer.parse_orders_csv(orders_path)
            summary["orders"] = import_orders(OrdersImportRequest(orders=orders))
        if events_paths:
            summary["events"] = {}
            for file_path in events_paths:
                file_name, events = importer.parse_events_jsonl(file_path)
                summary["events"][file_name] = import_events(EventsImportRequest(events=events))
        return summary

    app.state.import_files = import_files

    if seed_dir is not None:
        orders_file, events_files = importer.resolve_seed_files(seed_dir)
        import_files(
            orders_path=orders_file,
            events_paths=events_files,
            verify_dir=seed_dir if verify_seed_checksums else None,
        )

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
