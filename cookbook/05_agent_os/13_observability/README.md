# Observability

Use a trace to follow one run. Use metrics to see how several runs add up.
Start in the repository root with the demo environment. For tracing, install
the OpenTelemetry packages if they are missing.

```bash
uv pip install --python .venvs/demo/bin/python \
  opentelemetry-api opentelemetry-sdk openinference-instrumentation-agno
```

Set `OPENAI_API_KEY` before making model calls. Running an agent can incur
charges. The servers listen on `127.0.0.1:7777`. Run one at a time, use
a second terminal for requests and stop the server with Ctrl+C. Use sample
data because the databases can include prompts and replies.

## Capture a trace for an agent run

Enable tracing on AgentOS and follow a request from the agent to the model.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/basic.py
```

Run a request in another terminal and list the resulting traces.

```bash
base=http://127.0.0.1:7777
curl -sS "$base/agents/traced-assistant/runs" -F stream=false -F 'message=Explain tracing.'
curl -sS "$base/traces"
```

Copy the `trace_id` from the matching run and open `GET /traces/{trace_id}`.
The tree includes the agent and its model call. The server persists traces
in `tmp/observability_basic.db`.

## Compare synchronous and asynchronous span trees

Read both traces from SQLite and use the AgentOS trace schema to print nested spans.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/read_traces.py
```

This script makes two model calls and exits. Look for an `Agent.run` root
and an `Agent.arun` root. Compare their nested model calls and durations.
The script looks up each run by ID and removes its temporary database on exit.

## Search for traces from two agents

Combine status and agent filters, then compare the results from Python and AgentOS.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/filtering.py
```

In another terminal, send both agents a request. The server writes traces to
`tmp/observability_filtering.db`. Run the search command from the same working
directory to read that database.

```bash
base=http://127.0.0.1:7777
curl -sS "$base/agents/filter-news-agent/runs" -F stream=false -F 'message=Trace search is now available.'
curl -sS "$base/agents/filter-release-agent/runs" -F stream=false -F 'message=You can now combine trace filters.'
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/filtering.py --search
curl -sS "$base/traces/filter-schema"
curl -sS "$base/traces/search" -H 'Content-Type: application/json' -d '{
  "filter": {"op": "AND", "conditions": [
    {"op": "EQ", "key": "status", "value": "OK"},
    {"op": "OR", "conditions": [
      {"op": "EQ", "key": "agent_id", "value": "filter-news-agent"},
      {"op": "EQ", "key": "agent_id", "value": "filter-release-agent"}
    ]}
  ]},
  "group_by": "run"
}'
```

Compare the run IDs and counts. Expect two matches on a fresh database
after two successful requests. Try removing one agent from the filter.
The search command prints a request body you can reuse after each edit.

## Refresh daily usage

Compare runs, sessions and tokens before and after a second request in the same session.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/metrics.py
```

Run these commands in another terminal. The server stores the session and
daily totals in `tmp/observability_metrics.db`.

```bash
base=http://127.0.0.1:7777
curl -sS "$base/agents/metrics-agent/runs" -F stream=false \
  -F user_id=observability-user -F session_id=observability-metrics-session \
  -F 'message=Explain a daily usage report.'
curl -sS -X POST "$base/metrics/refresh?db_id=observability-metrics-db"
curl -sS "$base/metrics?db_id=observability-metrics-db"
```

Repeat all three requests. In a fresh database on the same day,
`agent_runs_count` rises from one to two while `agent_sessions_count`
stays at one. Check `token_metrics.total_tokens` for usage.
If refresh reports `disabled`, check `METRICS_CALCULATION_ENABLED`.

## Export trace batches to ClickHouse

Keep sessions in SQLite while writing spans and traces to a separate store.

Install `clickhouse-connect` in the demo environment. Use a development ClickHouse instance with a dedicated database. Set
`CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD` and `CLICKHOUSE_DATABASE` before
starting Python. The account needs permission to create the database and
tables on first use and to insert and read data. The default connection is
local HTTP at `127.0.0.1:8123`. For another local instance set `CLICKHOUSE_HOST`
and `CLICKHOUSE_PORT`. A TLS connection requires `secure=True` and the TLS port
on `ClickhouseDb`.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/13_observability/traces_to_clickhouse.py
```

In another terminal, run the agent. Allow time for the batch to arrive before
querying the trace store.

```bash
base=http://127.0.0.1:7777
curl -sS "$base/agents/clickhouse-traced-agent/runs" -F stream=false \
  -F session_id=clickhouse-trace-session -F 'message=Why batch trace writes?'
curl -sS "$base/traces?db_id=clickhouse-traces"
```

Match the returned run ID to the trace and inspect
`GET /traces/{trace_id}?db_id=clickhouse-traces`. Without `db_id` the
server returns 400 because it has two databases. SQLite keeps the session
in `tmp/observability_clickhouse_primary.db`. ClickHouse keeps the traces
and spans. Both stores persist after exit.

## Measure two agents in AgentOS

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
