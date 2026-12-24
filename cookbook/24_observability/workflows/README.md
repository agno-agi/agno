# Trace a workflow

Each example researches a topic, summarizes the findings, checks facts and
writes an article. Look for each step in the trace. Try changing the topic
and compare the number of tool calls.

Use the [demo environment](../../../scripts/demo_setup.sh) and set `OPENAI_API_KEY`.
Install `openinference-instrumentation-agno` and the exporter for your chosen
service. Both scripts make paid model calls, use web search and send run
data to the configured service. Verify the destination before running them.

## Langfuse

The [Langfuse example](langfuse_via_openinference_workflows.py) needs
`opentelemetry-exporter-otlp-proto-http`, `LANGFUSE_PUBLIC_KEY` and
`LANGFUSE_SECRET_KEY`. It defaults to the EU collector.

```bash
.venvs/demo/bin/python cookbook/24_observability/workflows/langfuse_via_openinference_workflows.py
```

## Arize Phoenix

The [Phoenix example](arize_phoenix_via_openinference_workflow.py) needs
`arize-phoenix-otel`, `ARIZE_PHOENIX_API_KEY` and your organization's
`PHOENIX_COLLECTOR_ENDPOINT`. The script sets `PHOENIX_API_KEY` from
`ARIZE_PHOENIX_API_KEY` for this process before registering the exporter.

```bash
.venvs/demo/bin/python cookbook/24_observability/workflows/arize_phoenix_via_openinference_workflow.py
```
