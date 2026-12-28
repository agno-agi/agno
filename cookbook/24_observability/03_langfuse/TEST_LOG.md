# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/03_langfuse/langfuse_structured_output.py` | PASS | The US exporter received the expected headers and the script displayed the stock symbol and market. |
| `python cookbook/24_observability/03_langfuse/langfuse_via_openinference.py` | PASS | The EU exporter received the expected headers and the asynchronous stream produced two spans. |
| `python cookbook/24_observability/03_langfuse/langfuse_via_openlit.py` | PASS | The US exporter received both headers and the simulated SDK disabled metrics, batching and events. |
