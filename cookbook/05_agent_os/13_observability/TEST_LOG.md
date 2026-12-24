# Test Log: 13_observability

## 24 December 2026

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
