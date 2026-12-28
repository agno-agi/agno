# Test Log: 13_observability

## 28 December 2026 · Reuse one filter in SQLite and HTTP

**PASS** Generated the JSON request without a key or database. Both interpreters returned the same two run IDs in the local and HTTP searches. Scripted responses yielded two runs in one session with 28 total tokens. The AgentOS report counted two runs across two agents. Checked tool spans, reasoning, branch traces, delayed export and separate session and trace stores. Used a SQLite substitute for ClickHouse. Confirmed missing pgvector and ClickHouse configuration stops setup. No live pgvector, ClickHouse or model calls.

## 24 December 2026 · Tracing guides

**PASS offline** in the development and demo environments. Ran the [documented examples](README.md) from temporary directories, with a fresh process per tracing configuration. The server checks used the AgentOS ASGI apps in process. Each run used the real OpenTelemetry processors, trace exporter and databases. The OpenAI SDK and Hacker News tool received synthetic HTTP responses. Web search returned a local fixture.

For every successful server run, the trace list matched the run ID and the detail tree matched every stored span ID and parent relationship. The checks inspected actual tool outputs and their presence in the following model requests. The numbers below describe these fixtures. A live model can choose different tools.

| File | Result |
| --- | --- |
| `trace_pricing.py` | The quote trace had a root, two model spans and a local tool result of 25. |
| `trace_knowledge.py` | A disposable local PostgreSQL 18 instance with pgvector retained one policy row across both starts. The second start skipped the document embedding. The search span returned the 30-day policy. Sessions stayed in PostgreSQL and traces in SQLite. |
| `trace_reasoning.py` | A tool request produced four spans including `think`. A direct answer produced two and no tool span. |
| `trace_agent.py` | Both the API and `--run` recorded four spans. The tool result included all three fixture headlines. A simulated HTTP 400 surfaced as a run failure. |
| `trace_team.py` | API and direct runs each produced eight spans. The news tool belonged to the reporter. OpenInference 1.2.9 nested the reporter under the delegation tool. Version 1.0.6 placed both under the team. |
| `trace_workflow.py` | The API and direct runs produced 17 spans with review and 12 without. Only the review branch made the second news lookup. The CLI rejected `--skip-review` without `--run`. |
| `trace_databases.py` | Immediate and scheduled export both delivered traces for two agents. The session files stayed separate. Omitting the required database ID returned 400. |
| `inspect_trace.py` | A missing file produced setup guidance. After the reporter ran, the script read the newest trace and slowest immediate child without a model request. |
| `read_traces.py` | Both sync and async roots had one model child and distinct run IDs. |

All nine scripts passed cold imports without creating files. The argument help checks, format, import sorting, lint, focused typing and cookbook pattern checks passed. No live model, embedding, search or Hacker News service, browser UI or listening socket was tested in this pass.

## 24 December 2026 · Initial examples

Ran the [documented examples](README.md) twice in fresh working directories
using the demo environment and local Agno. Tests intercepted model invocations
and blocked outbound sockets. Uvicorn served requests on ephemeral loopback
ports. Local storage, tracing, filtering and aggregation used the real code.
Live model calls and a ClickHouse server remain untested.

### basic.py

**PASS offline** Two requests returned trace IDs and detail trees with agent and model spans.

### read_traces.py

**PASS offline** Looked up both run IDs. The sync and async trees each included a model span. No database remained on exit.

### filtering.py

**PASS offline** Sent two requests per round. Verified the schema and the Python search command. Posting the printed query returned the same two then four run IDs across the two agents.

### metrics.py

**PASS offline** Refreshed daily totals twice. One session persisted, the run count rose from one to two and token usage rose from five to ten.

### traces_to_clickhouse.py

**PASS offline with stand-ins** The actual ClickHouse adapter sent trace and span inserts to a mocked driver. SQLite stored the session. A separate SQLite trace stand-in verified the API readback and span trees. Omitting the database ID returned 400 in both configurations. Live ClickHouse writes and reads were not exercised.

### os_metrics.py (2026-12-24)

**PASS offline** — Started the [documented example](README.md) twice on isolated loopback ports with external connections blocked. A scripted model powered two agent runs per start. Real SQLite persisted two then four runs with token totals 10 then 20. Checked refresh status, sessions, runs, tokens, latency and models. Live model usage was not tested.

## Earlier checks

Tested on 2026-07-24 against Agno source commit
`74c0bfb1499c2636aa7c3f1ccd8935ceeb824b4b`.

The `metrics.py` re-run was tested on 2026-11-02 against Agno source commit
`15d122eb33c6289d75d0173c596cfd85e7cc617b`, and `os_metrics.py` on 2026-11-04
against Agno source commit `8ee40639cbadd1c25bf2475645eb6f2a4db4f6ea`.
The 2026-11-05 `metrics.py` run with metrics calculation turned off was tested on uncommitted changes
on top of Agno source commit `3d6019f8754e93181aa66c5d361b6820f1274bce`.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in traced AgentOS server on port 7777 and
queried its health, rendered configuration, and trace-filter schema.

**Result:** `GET /health` returned `ok`; `GET /config` reported
`observability-basic-os` with `traced-assistant`; and
`GET /traces/filter-schema` returned 13 filterable fields, including `status`
and `agent_id`.

---

### read_traces.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the same `gpt-5.5` agent once with `run()` and once with
`arun()`, then used the in-process AgentOS ASGI app to call `GET /traces` and
`GET /traces/{trace_id}`.

**Result:** The list route returned both run IDs. Sync trace
`7c0654559a9cda523d90d5a387f2593a` contained an `Agent.run` root and
`OpenAIResponses.invoke` child; async trace
`056e2307116108a6767632294ebf5fff` contained an `Agent.arun` root and
`OpenAIResponses.ainvoke` child. Both trees had two spans with status `OK`.

---

### filtering.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Generated traces from two live `gpt-5.5` agents, built an
`AND(status=OK, OR(agent_id=...))` expression, and used it through both
`SqliteDb.get_traces()` and `POST /traces/search`.

**Result:** The Python query and AgentOS search each returned exactly the two
expected agents. `GET /traces/filter-schema` returned 13 fields and logical
operators `AND` and `OR`.

---

### traces_to_clickhouse.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Installed `clickhouse-connect`, started an isolated
`clickhouse/clickhouse-server` container on HTTP port 18123 with ephemeral
storage, and ran the checked-in split-store example against it.

**Result:** Run `7481a48e-f812-4aeb-a644-83e83048d3b4` persisted session
`clickhouse-trace-session` in SQLite and batched trace
`d932cd95a2e71a840ef053707edc64f4` into ClickHouse. Selected readback with
`db_id=clickhouse-traces` returned a two-span `OK` tree; the same request
without `db_id` returned the expected 400 because both databases were
registered. The scoped container was removed after the run.

---

### metrics.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the metrics agent with persisted session state, called
`POST /metrics/refresh`, and read the stored daily result from `GET /metrics`.

**Result:** Refresh returned one aggregate for 2026-07-24. Readback reported
one agent run, one agent session, one user, and 42 total tokens. Re-ran on
2026-11-02 with the `refresh` field printed: one agent run, one session, one
user, 43 total tokens, and the last refresh `completed`. On 2026-11-05, with
`METRICS_CALCULATION_ENABLED=false` and the agent run stubbed, the refresh
answered `disabled` and the script printed
`Refresh: disabled (Metrics calculation is turned off)` and stopped.

---

### os_metrics.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran `run_os_metrics_demo()` on 2026-11-04 against a fresh
local PostgreSQL: `metrics-researcher` and `metrics-summarizer` (`gpt-5.6-luna`)
ran once each as `observability-user`, then `POST /os/metrics/refresh`,
`GET /os/metrics/refresh/status` and the `/os/metrics/sessions`, `/runs`,
`/tokens` and `/models` routes were called for today on the in-process AgentOS
app.

**Result:** Printed the refresh `completed`, 2 sessions today, 2 runs today,
2 completed runs today, 99 tokens today, and 2 runs of `gpt-5.6-luna`.

---

## Validation

- All six runnable examples completed with live observed results.
- The basic server passed `/health`, `/config`, and trace-route discovery.
- On the 2026-07-24 run, recursive pattern validation checked exactly 5 Python
  files with 0 violations.
- Targeted Ruff format and check passed.
- Deprecated API, stale-model, non-final-status, emoji, and static-f-string
  scans returned no target hits.
- `git diff --check` passed for the lesson and the consumed legacy tree.
- The isolated ClickHouse container was removed and no lesson server remains.

### read_traces.py

**Status:** PASS (local, 2026-12-25)

**Description:** Read two trace trees from temporary SQLite in a fresh process.

**Result:** The synchronous and asynchronous runs each produced two spans with local instrumentation and simulated model responses. Verified with the development and demo interpreters with external connections blocked.

---
