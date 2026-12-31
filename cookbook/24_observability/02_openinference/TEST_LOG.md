# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/02_openinference/langsmith_via_openinference.py` | PASS | Both supported regions produced HTTP trace payloads. An unrelated origin was rejected before inference. |
| `python cookbook/24_observability/02_openinference/latitude_via_openinference.py` | PASS | The intercepted OTLP request included the bearer and project headers and the sample order spans. |
| `python cookbook/24_observability/02_openinference/logfire_via_openinference.py` | PASS | The exporter received the EU endpoint and authorization header. Streaming produced a model and an agent span. |
| `python cookbook/24_observability/02_openinference/opik_via_openinference.py` | PASS | Both the demo session ID and development metadata appeared in the trace. |
| `python cookbook/24_observability/02_openinference/phoenix_cloud.py` | PASS | The missing key and endpoint checks fired. A structured quote produced two spans under the default project. |
| `python cookbook/24_observability/02_openinference/phoenix_local.py` | PASS | The clean process configured port 6006. A Phoenix key or client headers blocked local registration. |
| `python cookbook/24_observability/02_openinference/phoenix_projects.py` | PASS | The four spans separated the quote from the news summary across two projects. |
