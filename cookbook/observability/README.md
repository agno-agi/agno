# Observability

Observability examples for tracing and monitoring Agno agents, teams, and workflows.

## Root Integrations

- `agent_ops.py`
- `arize_phoenix_moving_traces_to_different_projects.py`
- `arize_phoenix_via_openinference.py`
- `arize_phoenix_via_openinference_local.py`
- `atla_op.py`
- `compact_tool_results.py` demonstrates lossless tool result storage with two exporters.
- `confident_ai.py`
- `langfuse_via_openinference.py`
- `langfuse_via_openinference_response_model.py`
- `langfuse_via_openlit.py`
- `langsmith_via_openinference.py`
- `langtrace_op.py`
- `langwatch_op.py`
- `latitude_via_openinference.py`
- `logfire_via_openinference.py`
- `mlflow_via_openinference.py`
- `maxim_ops.py`
- `opik_via_openinference.py`
- `the_context_company.py`
- `trace_to_database.py`
- `traceloop_op.py`
- `weave_op.py`

## Subdirectories

- [`teams`](./teams/): Multi-agent team tracing examples.
- [`workflows`](./workflows/): Workflow tracing examples.

## Run

```bash
.venvs/demo/bin/python cookbook/observability/<file>.py
```

## Compact tool result storage

`setup_tracing(db=db)` and `DatabaseSpanExporter(db=db)` compact matching tool
results of at least 1,024 characters by default. Agno keeps the original tool
span and restores the model input in `get_span()` and `get_spans()`. Other
OpenTelemetry exporters receive the original attributes.

Keep all spans of a trace together. Upgrade Agno readers before writers.
Direct database readers and older Agno versions can see missing message
content on compact rows. Use `compact_tool_results=False` for self-contained
new rows. This setting does not rewrite existing traces.

Stores without reference support and Redis or Valkey with per-record expiry
keep full inputs. Non-transactional stores wait for the database to acknowledge
tool writes before referencing them. An unconfirmed tool write leaves the
model input intact. Single-span reads fetch missing tools in batches.

During a run, the exporter can reuse an unchanged message prefix to avoid
parsing and hashing the same tool results again. It caches up to 16 prefixes
of at most 262,144 characters each and releases a prefix when its root span
is stored. Edited histories and cache misses use the full comparison.
