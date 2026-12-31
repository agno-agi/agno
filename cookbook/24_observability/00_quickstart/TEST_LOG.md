# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/00_quickstart/trace_order.py` | PASS | The workflow returned the Tuesday shipment. SQLite recorded one workflow and two ordered step spans. The temporary file was removed. |
| `python cookbook/24_observability/00_quickstart/trace_to_database.py` | PASS | A simulated Hacker News lookup and two model responses produced a trace ID, tool name and saved SQLite spans. |
