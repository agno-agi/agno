# Trace a Langfuse agent

Choose a script for your project’s region. With an Agno checkout, install `openai` and `opentelemetry-exporter-otlp-proto-http`. Set `OPENAI_API_KEY`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. These examples call paid models and can send prompts, market data, web search results and responses to Langfuse.

| Script | Default region | Additional packages | What to inspect |
| --- | --- | --- | --- |
| [Stream two quotes](langfuse_via_openinference.py) | EU | `openinference-instrumentation-agno yfinance` | Look for two price lookups under the agent. |
| [Return a typed quote](langfuse_structured_output.py) | US | `openinference-instrumentation-agno yfinance` | Compare the stock symbol and date with the response in the trace. |
| [Trace with OpenLIT](langfuse_via_openlit.py) | US | `openlit ddgs` | Look for the search and the answer containing a source. |

The HTTP exporter receives its endpoint and ingestion headers directly. Check the `endpoint` value before running the script. The EU host is `cloud.langfuse.com` and the US host is `us.cloud.langfuse.com`. For local Langfuse with OTLP support, use a local project’s keys and `http://localhost:3000/api/public/otel/v1/traces`.

Run one command from the repository root in a fresh process.

```bash
python cookbook/24_observability/03_langfuse/langfuse_via_openinference.py
python cookbook/24_observability/03_langfuse/langfuse_structured_output.py
python cookbook/24_observability/03_langfuse/langfuse_via_openlit.py
```

Next, look for [team calls](../04_teams/) or [workflow steps](../05_workflows/) in the same project.
