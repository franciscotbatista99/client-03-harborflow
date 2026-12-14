# client-03-harborflow – HarborFlow exception management

Operational exception management service for **HarborFlow Logistics**, a fictional B2B freight coordinator (HAW Hamburg course project, customer project 03, Sessions 9–12). *Synthetic course project — no external messages or notifications are ever sent.*

This is a separate product repository. It is developed through the team's existing Software Factory ([`cait33/agentic_ai`](https://github.com/cait33/agentic_ai), project config `projects/harborflow-03.json`, ADR 0009) and **runs and is tested locally and deterministically without the Factory, an LLM, or external services**.

Previous customer products remain separate and unchanged in their own repositories:
- Customer 01 (Nordwerk website): [`client-01-website`](https://github.com/franciscotbatista99/client-01-website), frozen at tag `v1.0` (`f1575ad`).
- Customer 02 (HansePack quotation calculator): [`client-02-quotation`](https://github.com/franciscotbatista99/client-02-quotation), frozen at release `HP-V2` (`9a8c1f2`).

## Status

| Session | Scope | State |
|---|---|---|
| S9 (14.12.) | Separate product repo, unchanged customer fixtures (`SHA256SUMS.json`), FastAPI contract endpoints + SQLite store, HF-V1 vertical slice (`harborflow/rules.py` at `47d77af`, merged at `c52d93c`, current HEAD `c5e7f67`), 63 product tests + public black-box smoke check | done |
| S10 | Full persistence across restarts, small browser UI for customer/exception review, human decision & append-only audit workflow, release candidate (`HF-AC07`–`HF-AC09`) | planned |
| S11 | Change request `CR-03` (`HF-V2` rule update, `HF-AC10`) | planned |
| S12 | Partner integration challenge (`CR-04`, `HF-AC11`) | planned |

Customer issue with scope, clarifying questions, and documented assumptions: [issue #1](https://github.com/franciscotbatista99/client-03-harborflow/issues/1).

## Rule version (`HF-V1`)

- **Composite keys & isolation:** Orders are uniquely keyed by `(customer_id, order_id)`; events are uniquely keyed by `(customer_id, event_id)` and must reference an existing order of the **same** `customer_id` (otherwise `unknown_order`, zero cross-customer state change). Identical repeats increment `duplicates`; differing payloads for the same key are rejected as `duplicate_conflict`.
- **Deterministic state & ordering:** All timestamps use strict UTC (`YYYY-MM-DDTHH:MM:SSZ`). Effective order status and `latest_eta` are determined by the event with the maximum `(event_time, event_id)` pair—independent of import/arrival order—with `PLANNED` and `latest_eta = planned_delivery_at` as fallback when no events exist (or `eta: null`).
- **HF-V1 exception thresholds:**
    - Terminal statuses `DELIVERED` and `CANCELLED` suppress exceptions.
    - `delay_minutes = max(0, int((latest_eta - planned_delivery_at).total_seconds() // 60))`
    - `< 30` min: no exception
    - `30..89` min: `severity = "warning"`, `proposed_action = "request_update"`
    - `>= 90` min: `severity = "critical"`, `proposed_action = "notify_customer"`
    - `priority` (`standard` | `express`) does not change thresholds.
- **Untrusted data & human-in-the-loop:** Event `note` fields are stored and returned strictly as literal strings (max 2,000 characters), never evaluated or interpreted. Decisions (`POST /api/v1/decisions`) require an explicit human reviewer and reason, create an append-only audit record, and always return `external_notification_sent: false`.

## Requirements

- Python 3.12+
- `fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `pytest`, `httpx` (or `pip install -r requirements.txt` if present)

```bash
python -m venv venv
source venv/bin/activate          # Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install fastapi uvicorn pydantic python-multipart pytest httpx