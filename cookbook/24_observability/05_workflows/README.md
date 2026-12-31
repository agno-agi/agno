# Compare workflow traces

Choose a provider and run each command in a fresh process from the repository root. Install the Agno checkout and `openai`, then set `OPENAI_API_KEY`. These examples can make several paid model requests. Prompts, tool results and responses may appear in your tracing project.

## Inspect the research steps

The Phoenix and Langfuse workflows use `ddgs` and `openinference-instrumentation-agno`. They can search the web. Look for four steps under one workflow span. The second command omits the fact check so you can see which spans disappear.

### Phoenix

Install `arize-phoenix-otel`. Set `ARIZE_PHOENIX_API_KEY` and your organization’s `PHOENIX_COLLECTOR_ENDPOINT`. The script copies the key to `PHOENIX_API_KEY` for this process.

```bash
python cookbook/24_observability/05_workflows/phoenix_workflow.py
python cookbook/24_observability/05_workflows/phoenix_workflow.py --skip-fact-check
```

### Langfuse

Install `opentelemetry-exporter-otlp-proto-http`. Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. The exporter uses the EU collector. [Check your region](../03_langfuse/) first.

```bash
python cookbook/24_observability/05_workflows/langfuse_workflow.py
python cookbook/24_observability/05_workflows/langfuse_workflow.py --skip-fact-check
```

## Wrap a function with Traceloop

Install `traceloop-sdk` and set `TRACELOOP_API_KEY`. The decorator wraps an ordinary Python function that calls one agent. Look for `data_analysis_pipeline` in `agno_workflows`.

```bash
python cookbook/24_observability/05_workflows/traceloop_workflow.py
```
