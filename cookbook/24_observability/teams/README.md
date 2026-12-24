# Trace a team in Langfuse

[Run a financial analysis team](langfuse_via_openinference_team.py) and inspect
the market and news agents' contributions to the answer.

Use the [demo environment](../../../scripts/demo_setup.sh). Install
`openinference-instrumentation-agno` and `opentelemetry-exporter-otlp-proto-http`.
Set `OPENAI_API_KEY`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`.
The script makes paid model calls, looks up market data and news and sends
traces to the US collector by default. Check your region before running it.

```bash
.venvs/demo/bin/python cookbook/24_observability/teams/langfuse_via_openinference_team.py
```

Look for the team and its member spans in Langfuse. Change `run_mode` from
`sync` to `async` to compare both execution paths.
