from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class HarborFlowStore:
    """SQLite-backed storage scoped by customer_id."""

    def __init__(self, db_path: str | None = None) -> None:
        resolved = db_path or os.environ.get("HARBORFLOW_DB_PATH") or ":memory:"
        self.db_path = resolved
        if resolved != ":memory:":
            Path(resolved).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(resolved, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    customer_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    carrier TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    planned_delivery_at TEXT NOT NULL,
                    PRIMARY KEY (customer_id, order_id)
                );

                CREATE TABLE IF NOT EXISTS events (
                    customer_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    status TEXT NOT NULL,
                    eta TEXT,
                    note TEXT,
                    PRIMARY KEY (customer_id, event_id)
                );

                CREATE TABLE IF NOT EXISTS audit_decisions (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    external_notification_sent INTEGER NOT NULL DEFAULT 0
                );
                """
            )

    def upsert_order(self, order: dict[str, Any]) -> str:
        cur = self._conn.execute(
            "SELECT carrier, destination, priority, planned_delivery_at FROM orders WHERE customer_id = ? AND order_id = ?",
            (order["customer_id"], order["order_id"]),
        )
        row = cur.fetchone()
        if row is not None:
            same = (
                row["carrier"] == order["carrier"]
                and row["destination"] == order["destination"]
                and row["priority"] == order["priority"]
                and row["planned_delivery_at"] == order["planned_delivery_at"]
            )
            return "duplicate" if same else "duplicate_conflict"

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO orders (customer_id, order_id, carrier, destination, priority, planned_delivery_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    order["customer_id"],
                    order["order_id"],
                    order["carrier"],
                    order["destination"],
                    order["priority"],
                    order["planned_delivery_at"],
                ),
            )
        return "accepted"

    def order_exists(self, customer_id: str, order_id: str) -> bool:
        cur = self._conn.execute(
            "SELECT 1 FROM orders WHERE customer_id = ? AND order_id = ?",
            (customer_id, order_id),
        )
        return cur.fetchone() is not None

    def upsert_event(self, event: dict[str, Any]) -> str:
        if not self.order_exists(event["customer_id"], event["order_id"]):
            return "unknown_order"

        eta = event.get("eta")
        note = event.get("note")
        cur = self._conn.execute(
            "SELECT order_id, event_time, status, eta, note FROM events WHERE customer_id = ? AND event_id = ?",
            (event["customer_id"], event["event_id"]),
        )
        row = cur.fetchone()
        if row is not None:
            same = (
                row["order_id"] == event["order_id"]
                and row["event_time"] == event["event_time"]
                and row["status"] == event["status"]
                and row["eta"] == eta
                and row["note"] == note
            )
            return "duplicate" if same else "duplicate_conflict"

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO events (customer_id, event_id, order_id, event_time, status, eta, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["customer_id"],
                    event["event_id"],
                    event["order_id"],
                    event["event_time"],
                    event["status"],
                    eta,
                    note,
                ),
            )
        return "accepted"

    def list_orders(self, customer_id: str) -> list[dict[str, Any]]:
        cur = self._conn.execute(
            """
            SELECT customer_id, order_id, carrier, destination, priority, planned_delivery_at
            FROM orders
            WHERE customer_id = ?
            ORDER BY order_id ASC
            """,
            (customer_id,),
        )
        return [dict(r) for r in cur.fetchall()]

    def list_events_for_order(self, customer_id: str, order_id: str) -> list[dict[str, Any]]:
        cur = self._conn.execute(
            """
            SELECT customer_id, order_id, event_id, event_time, status, eta, note
            FROM events
            WHERE customer_id = ? AND order_id = ?
            ORDER BY event_time ASC, event_id ASC
            """,
            (customer_id, order_id),
        )
        return [dict(r) for r in cur.fetchall()]

    def record_decision(
        self,
        customer_id: str,
        order_id: str,
        action: str,
        reviewer: str,
        decision: str,
        reason: str,
    ) -> dict[str, Any]:
        recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO audit_decisions
                    (customer_id, order_id, action, reviewer, decision, reason, recorded_at, external_notification_sent)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (customer_id, order_id, action, reviewer, decision, reason, recorded_at),
            )
            audit_id = int(cur.lastrowid)
        return {
            "audit_id": audit_id,
            "customer_id": customer_id,
            "order_id": order_id,
            "action": action,
            "reviewer": reviewer,
            "decision": decision,
            "reason": reason,
            "recorded_at": recorded_at,
            "external_notification_sent": False,
        }

    def list_audit(self, customer_id: str) -> list[dict[str, Any]]:
        cur = self._conn.execute(
            """
            SELECT audit_id, customer_id, order_id, action, reviewer, decision, reason, recorded_at, external_notification_sent
            FROM audit_decisions
            WHERE customer_id = ?
            ORDER BY audit_id ASC
            """,
            (customer_id,),
        )
        results = []
        for r in cur.fetchall():
            item = dict(r)
            item["external_notification_sent"] = bool(item["external_notification_sent"])
            results.append(item)
        return results
