# Observability

AgentOS turns execution telemetry into an operational API: traces reveal the
span-by-span path through runs, while metrics aggregate persisted activity by
day. This lesson closes both loops by generating data and reading it back
through the same routes used by monitoring clients.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Enable tracing with `tracing=True` and discover the trace routes. |
| `read_traces.py` | Run sync and async agents, fetch their traces, and print the nested span trees. |
| `filtering.py` | Build a `FilterExpr`, inspect the filter schema, and execute an advanced trace search. |
| `traces_to_clickhouse.py` | Split transactional sessions from a batched ClickHouse trace store and select it with `db_id`. |
| `metrics.py` | Refresh daily metrics from persisted sessions and read the aggregate back. |
| [os_metrics.py](os_metrics.py) | Run two agents, refresh the aggregates and read their combined usage through the OS metrics routes. |

## Prerequisites

Set `OPENAI_API_KEY` for the live agent runs. The demo environment also needs
the OpenTelemetry packages used by Agno tracing:

```bash
uv pip install --python .venvs/demo/bin/python \
  opentelemetry-api opentelemetry-sdk openinference-instrumentation-agno
```

The ClickHouse example additionally needs the Python driver and a local
server:

```bash
uv pip install --python .venvs/demo/bin/python clickhouse-connect
./cookbook/scripts/run_clickhouse.sh
```

The helper exposes ClickHouse on port `8123` with user `ai`, password `ai`.
Override `CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`,
`CLICKHOUSE_PASSWORD`, or `CLICKHOUSE_DATABASE` when your service differs.

## Run the examples

Start the smallest traced AgentOS:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/basic.py
```

After calling its served agent, inspect `GET /traces`,
`GET /traces/{trace_id}`, `POST /traces/search`, and
`GET /traces/filter-schema`. The same `tracing=True` switch instruments local
agents, teams, and workflows registered with that OS.

### Measure two runs in AgentOS

Set `OPENAI_API_KEY` and start the server. The next two agent requests use paid model calls. This example stores sessions, runs and metrics in `tmp/os_metrics.db` so totals carry over between restarts.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/os_metrics.py
```

In another terminal, run both agents and start a metrics refresh.

```bash
base=http://127.0.0.1:7777
curl -s "$base/agents/metrics-researcher/runs" \
  -F 'user_id=observability-user' -F 'stream=false' -F 'message=Explain tracing.'
curl -s "$base/agents/metrics-summarizer/runs" \
  -F 'user_id=observability-user' -F 'stream=false' -F 'message=Traces help locate a slow tool call.'
curl -s -X POST "$base/os/metrics/refresh"
curl -s "$base/os/metrics/refresh/status"
```

If the refresh is still running, check the status again before reading the totals.

```bash
curl -s "$base/os/metrics/runs"
curl -s "$base/os/metrics/sessions"
curl -s "$base/os/metrics/tokens"
curl -s "$base/os/metrics/models"
curl -s "$base/os/metrics/latency"
```

Look for two completed runs in a fresh database. Repeat the requests to see the totals grow. The default window covers 30 days. To narrow it, add `?starting_date=YYYY-MM-DD&ending_date=YYYY-MM-DD` to a request. The users route needs a user directory. Stop the server with Ctrl+C.

### Inspect the underlying data

The other files generate and inspect their own data in one process:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/read_traces.py
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/filtering.py
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/metrics.py
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/traces_to_clickhouse.py
```

## Dedicated trace storage

`traces_to_clickhouse.py` keeps mutable session state in SQLite and sends only
trace and span writes to ClickHouse. It calls `setup_tracing()` directly to
configure batch export; `AgentOS(tracing=True)` is the simpler path when the
default exporter settings are sufficient.

Because the split-store OS registers both database IDs, requests to
`GET /traces` are ambiguous until the client passes
`db_id=clickhouse-traces`. ClickHouse is intentionally a traces-only adapter;
use a transactional row store for sessions, memories, knowledge, evals, and
component configuration.
