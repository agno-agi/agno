# Trace an agent with a provider SDK

Choose one provider and run its example from the repository root. Use a test project. Model requests can incur charges and traces may include prompts, tool results and answers. Each example configures instrumentation for its process.

Use the local Agno checkout and install the packages in the row you choose. Set `OPENAI_API_KEY` and install `openai` for every example except LangDB, which supplies model access through its gateway.

| Script | Additional packages | Settings and what to inspect |
| --- | --- | --- |
| [LangWatch](langwatch_agent.py) | `langwatch openinference-instrumentation-agno` | Set `LANGWATCH_API_KEY`. Find the call to `order_status` for order A42. |
| [The Context Company](the_context_company.py) | `"contextcompany[agno]>=1.9.1"` | Set `TCC_API_KEY`. Find the order trace by session `session-123`. |
| [Confident AI](confident_ai.py) | `confident-trace` | Set `CONFIDENT_API_KEY`. Look for a draft and revision in one support turn. For EU projects set `CONFIDENT_OTEL_ENDPOINT=https://eu.otel.confident-ai.com/v1/traces`. |
| [AgentOps](agent_ops.py) | `agentops` | Set `AGENTOPS_API_KEY`. Find the story prompt and answer. |
| [Weave](weave_agent.py) | `weave` | Set `WANDB_API_KEY`. Inspect the decorated call in project `agno`. |
| [Langtrace](langtrace_agent.py) | `langtrace-python-sdk yfinance` | Configure the SDK with `LANGTRACE_API_KEY`. Look for the stock quote request. |
| [Maxim](maxim_agent.py) | `maxim-py yfinance` | Set `MAXIM_API_KEY` and `MAXIM_LOG_REPO_ID`. Compare the printed tools with the trace. |

Run the corresponding command. The two stock examples can call Yahoo Finance.

```bash
python cookbook/24_observability/01_agent_sdks/langwatch_agent.py
python cookbook/24_observability/01_agent_sdks/the_context_company.py
python cookbook/24_observability/01_agent_sdks/confident_ai.py
python cookbook/24_observability/01_agent_sdks/agent_ops.py
python cookbook/24_observability/01_agent_sdks/weave_agent.py
python cookbook/24_observability/01_agent_sdks/langtrace_agent.py
python cookbook/24_observability/01_agent_sdks/maxim_agent.py
```

## Compare export modes

Install `traceloop-sdk` and set `TRACELOOP_API_KEY`. Compare the same question in `agno_agent` and `agno_dev`. Both send traces. The second exports each span immediately. The async example uses a local forecast and a remote model.

```bash
python cookbook/24_observability/01_agent_sdks/traceloop_agent.py
python cookbook/24_observability/01_agent_sdks/traceloop_agent.py --no-batch
python cookbook/24_observability/01_agent_sdks/traceloop_async.py
```

## Follow order A42 through a team

Install `openlit`. Start in the terminal, then add a team leader and look for the delegated lookup. Without `--console`, start an OTLP HTTP collector on port 4318. For `--custom`, also install `opentelemetry-exporter-otlp-proto-http`.

```bash
python cookbook/24_observability/01_agent_sdks/openlit_agent.py --console
python cookbook/24_observability/01_agent_sdks/openlit_agent.py --console --team
```

For LangDB, install `"pylangdb[agno]" openai`. Set `LANGDB_API_KEY`, `LANGDB_PROJECT_ID` and your regional `LANGDB_API_BASE_URL`. The gateway needs access to `openai/gpt-4.1` and the team leader uses `xai/grok-4`.

```bash
python cookbook/24_observability/01_agent_sdks/langdb.py
python cookbook/24_observability/01_agent_sdks/langdb.py --team
```
