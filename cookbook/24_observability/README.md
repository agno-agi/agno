# Observability

Which step handled an order, and how long did it take? Trace a workflow on your machine, then follow a model request through the tools and agents it calls.

## Inspect a local trace

From the repository root, install the checkout and tracing packages in your development environment. The [order example](00_quickstart/trace_order.py) uses two Python functions and a temporary SQLite database. You can run it without a model key or tracing service.

```bash
uv pip install -e libs/agno sqlalchemy openinference-instrumentation-agno 'opentelemetry-sdk<1.46'
LITELLM_LOCAL_MODEL_COST_MAP=True python cookbook/24_observability/00_quickstart/trace_order.py
```

Order A42 shipped on Tuesday. Find the workflow span and the two child spans for the lookup and the message. [Try a different order or trace a Hacker News request](00_quickstart/).

## Choose what to trace

| Section | What you can inspect |
| --- | --- |
| [00 · Quickstart](00_quickstart/) | A local workflow and a persistent agent trace in SQLite |
| [01 · Agent SDKs](01_agent_sdks/) | AgentOps, Weave, Confident AI, LangWatch, The Context Company, Langtrace, Maxim, Traceloop, OpenLIT and LangDB |
| [02 · OpenInference](02_openinference/) | Order lookups and stock quotes in LangSmith, Latitude, Phoenix, Logfire and Opik |
| [03 · Langfuse](03_langfuse/) | Streaming, structured output and OpenLIT instrumentation |
| [04 · Teams](04_teams/) | Delegated tasks and synchronous or asynchronous team runs |
| [05 · Workflows](05_workflows/) | How skipping a step changes the trace and how to wrap a function in a span |
| [06 · MLflow](06_mlflow/) | Compare autologging with OTLP and serve a documentation assistant |

## Before exporting

Use test data. A trace can contain prompts, tool arguments, results and user identifiers. Model calls and hosted tracing can incur charges. Choose a test project and verify the collector and region before sending data.

Run one example per process. Instrumentation can affect every agent in the process. Start with a clean shell to avoid unrelated OTLP settings. Check your project for the trace even when the agent prints a successful answer.

## Historical example

The hosted Atla service shut down. The [original example](https://github.com/agno-agi/agno/blob/8f36eaf2d18e91afa7b327eec66a3cd3685dcb87/cookbook/observability/atla_op.py) remains available for reference.
