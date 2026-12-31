# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/01_agent_sdks/agent_ops.py` | PASS | The SDK initialized before the scripted story response. |
| `python cookbook/24_observability/01_agent_sdks/confident_ai.py` | PASS | The revision included the draft in the same support turn. Shutdown ran after success and after a provider failure. |
| `python cookbook/24_observability/01_agent_sdks/langdb.py` | PASS | The local gateway fixture received the agent and team requests. The team delegated the order lookup. |
| `python cookbook/24_observability/01_agent_sdks/langtrace_agent.py` | PASS | The simulated SDK initialized and the agent printed a response. |
| `python cookbook/24_observability/01_agent_sdks/langwatch_agent.py` | PASS | The SDK received the Agno instrumentor and the agent called the sample order tool. |
| `python cookbook/24_observability/01_agent_sdks/maxim_agent.py` | PASS | The run used a simulated quote. Missing settings and instrumentation failure stopped the lookup. |
| `python cookbook/24_observability/01_agent_sdks/openlit_agent.py` | PASS | Checked console, collector and custom provider settings. The custom provider serialized a sample span. |
| `python cookbook/24_observability/01_agent_sdks/the_context_company.py` | PASS | The sample lookup ran inside the configured metadata context. |
| `python cookbook/24_observability/01_agent_sdks/traceloop_agent.py` | PASS | Checked default batching and immediate export with the same question. |
| `python cookbook/24_observability/01_agent_sdks/traceloop_async.py` | PASS | The local forecast tool supplied the answer to the second model call. |
| `python cookbook/24_observability/01_agent_sdks/weave_agent.py` | PASS | The SDK initialized for the story prompt and the decorated call returned the response. |
