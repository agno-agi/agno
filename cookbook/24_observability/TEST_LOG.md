# Verification

## 2026-12-25 · Local trace checks

Both development and demo environments passed credential-free imports and offline runs with simulated model responses. OpenInference recorded real spans in memory. Phoenix registration and OTLP export were replaced locally. No dashboard, market data, search or live service was tested.

### arize_phoenix_moving_traces_to_different_projects.py

**Status:** PASS (offline)

**Description:** Route the two async agent runs to separate Phoenix projects.

**Result:** Missing key and endpoint checks fired before registration. The agent and model spans for stock data used `default`. The search pair used `Testing-agno`.

---

### langfuse_via_openinference_response_model.py

**Status:** PASS (offline)

**Description:** Validate the stock schema and Langfuse configuration.

**Result:** The structured response displayed TSLA and the USA market. The run produced an agent span with a model child and configured the US endpoint with ingestion version 4.

---

### opik_via_openinference.py

**Status:** PASS (offline)

**Description:** Check Opik trace context.

**Result:** The local spans included `demo-session-001` and the development metadata. The model span was a child of the agent run.

---

## 2026-12-25 · Maxim and Traceloop guide examples

Each command below ran twice with both the development and demo interpreters
in temporary directories. Agno constructed and ran the agents and team. HTTP
responses, the Yahoo Finance quote and both tracing SDKs were simulated.
Network access and child processes were blocked. No API keys, live data or
trace exports were used. Neither tracing SDK was installed, so compatibility,
dashboard visibility and export timing remain unverified.

All four imports were silent and made no requests or working directory
changes without credentials or optional SDKs. Each script stopped before
running a model with a missing required setting or a simulated instrumentation
exception. All four surfaced a synthetic provider error.

### [maxim_agent.py](maxim_agent.py)

**Status:** PASS (offline)

**Description:** Run `python cookbook/24_observability/maxim_agent.py`.

**Result:** Instrumentation preceded agent construction. Only the stock price
tool was advertised. Its TSLA result reached the model's second request and
the script printed the tool name and reply.

### [traceloop_agent.py](traceloop_agent.py)

**Status:** PASS (offline)

**Description:** Run `python cookbook/24_observability/traceloop_agent.py`,
then repeat with `--no-batch`.

**Result:** The same question reached both runs. The first initialized
`agno_agent` with batching, the second `agno_dev` without batching.
The application names and replies printed. `--help` worked without SDKs.

### [traceloop_team.py](traceloop_team.py)

**Status:** PASS (offline)

**Description:** Run `python cookbook/24_observability/traceloop_team.py`.

**Result:** After initialization of `agno_team`, the leader delegated to the
researcher and then the writer. The writer received the research notes and
the leader received the draft. The count was two and the final reply printed.

### [traceloop_async.py](traceloop_async.py)

**Status:** PASS (offline)

**Description:** Run `python cookbook/24_observability/traceloop_async.py`.

**Result:** In `agno_async`, the first async request triggered the local
weather function. Its forecast reached the second request. The script printed
the tool name and answer. An unknown city returned the no-sample message.

## 25 December 2026 · Follow a local trace after Atla

### trace_to_database.py

**Status:** PASS (offline)

**Description:** `python cookbook/24_observability/trace_to_database.py` — Follow an agent, model and Hacker News lookup through a real local SQLite trace.

**Result:** Both interpreters printed a trace ID, a tool span and the answer. Each run used a fresh temporary working directory and simulated Hacker News and OpenAI responses. The database contained trace and span tables. No Atla SDK, external telemetry or live provider was used.

---

## 2026-12-25 · Tracing destinations

Both development and demo environments ran these scripts with outbound
connections blocked. Model responses and optional vendor setup calls used
fixtures. The OpenInference instrumentor, OTLP HTTP serialization, Agno
agents, teams and tool functions ran locally. The HTTP transport captured
spans before delivery. Vendor SDK compatibility and live ingestion remain
unverified.

### agent_ops.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/agent_ops.py`. Trace one story prompt.

**Result:** Recorded initialization and printed the fixture story.

---

### weave_op.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/weave_op.py`. Log a decorated call.

**Result:** Selected project `agno`, applied the decorator and printed the returned story.

---

### confident_ai.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/confident_ai.py`. Group the draft and revision.

**Result:** Verified thread `chat-42`, the first answer in the next request and shutdown on success and model error.

---

### langdb.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/langdb.py`. Compare a gateway lookup with `--team`.

**Result:** Verified project URL, credentials, both model IDs, delegation and the Tuesday tool result.

---

### openlit_agent.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/openlit_agent.py`. Compare collector, `--console`, `--team` and `--custom`.

**Result:** Checked setup arguments and delegation. Captured a real test span from the custom provider at the local OTLP URL.

---

### langwatch_op.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/langwatch_op.py`. Instrument the order lookup.

**Result:** Recorded an Agno instrumentor and confirmed the second request contained the tool result.

---

### the_context_company.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/the_context_company.py`. Run the async order lookup in an OpenInference context.

**Result:** Called the setup fixture once and passed the local shipping date to the second request.

---

### langsmith_via_openinference.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/langsmith_via_openinference.py`. Export the order lookup over HTTP.

**Result:** Decoded agent, model and tool spans for US and EU endpoints, verified headers and rejected an unknown origin before any model call.

---

### latitude_via_openinference.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/latitude_via_openinference.py`. Export the async order lookup.

**Result:** Decoded the agent, model and tool spans and verified the ingestion URL, bearer token and project header.

---

### mlflow_via_openinference.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/mlflow_via_openinference.py`. Export async spans to experiment 0.

**Result:** Decoded agent, tool and model spans with the experiment header for both default and custom tracking URIs.

---

### mlflow_via_autolog.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/mlflow_via_autolog.py`. Enable autologging before the order lookup.

**Result:** Recorded the custom tracking URI, default experiment and autolog setup. The agent used the shipping date.

---

### mlflow_agent_os.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/24_observability/mlflow_agent_os.py`. Construct the local documentation assistant.

**Result:** Verified the loopback factory settings, custom experiment, autolog setup and generated agent routes. Startup required a key. Run requests with missing and invalid keys returned 401. Authenticated agent lookup returned 200. OpenAPI warned about the existing duplicate `get_config` operation ID. No listener or live MCP session started.

---

## 2026-12-24 · Guide examples

**Status:** PASS offline in both development and demo environments.

**Description:** Ran with empty working directories and network access blocked.
The examples imported without output, files in those directories, environment
changes or model calls. All state was temporary.

**Result:**

- [trace_to_database.py](trace_to_database.py) saved two distinct four-span traces
  to one SQLite database with real OpenInference instrumentation. Each run printed
  its own agent, model and tool spans. No raw fixture tool result appeared in the
  summary. Missing traces, empty span lists and failed runs raised errors.
- [maxim_ops.py](maxim_ops.py) delegated to the finance agent. A second question
  saw the prior answer. Blank input and both exit commands made no model calls.
- [traceloop_op.py](traceloop_op.py) registered the named workflow.
  It, Maxim, [agent_ops.py](agent_ops.py) and [weave_op.py](weave_op.py)
  surfaced failed runs and printed successful replies.
- [langtrace_op.py](langtrace_op.py) initialized before the stock query.
  The [cloud](arize_phoenix_via_openinference.py) and
  [local](arize_phoenix_via_openinference_local.py) Phoenix examples selected
  different projects. Missing cloud configuration stopped the run.
- [Logfire](logfire_via_openinference.py), [Langfuse OpenInference](langfuse_via_openinference.py)
  and [Langfuse OpenLIT](langfuse_via_openlit.py) rejected missing credentials.
  Intercepted five OTLP HTTP requests per environment and checked destinations,
  authentication headers and Langfuse ingestion settings. The OpenLIT case
  used an explicit test span.

Model replies and Hacker News data were fixtures. AgentOps, Maxim, Weave,
Traceloop, Langtrace, Phoenix and OpenLIT used stand-ins. OpenTelemetry HTTP
exporters came from the local package cache and matched the installed SDKs
(1.45.3 and 1.44.0). No live dashboards or provider accounts were checked.

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** An OpenTelemetry 1.45.3 HTTP exporter constructed five Langfuse requests
with the expected regional path, Basic header and ingestion version 4. The
MLflow request used `/v1/traces` with experiment 0 even when the base URL
had a trailing slash. Requests were intercepted before network I/O. A
stand-in recorded the OpenLIT initialization flags. No live provider, MLflow
server or installed OpenLIT SDK was exercised.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability --recursive
```

**Result:** All 25 scripts passed the recursive checker and Ruff. Each imported without
creating files, changing environment variables or starting a model run.
The entry points constructed the examples with model responses, provider
instrumentation and trace exporters replaced. Checked the Opik attribute
context with OpenInference. No live exports, service authentication or stored
trace contents were verified. See [teams](teams/TEST_LOG.md) and
[workflows](workflows/TEST_LOG.md) for the nested examples.

## Earlier checks

Paths below reflect the new folder names.

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations. Runtime execution of individual cookbook scripts was not performed in this pass.

---
### confident_ai.py

**Status:** PASS

**Description:** Sends Agno agent traces to Confident AI through `confident-trace`. Calls `init()` once at startup, runs a HackerNews agent twice (one plain run, one inside `trace_context` with tags, metadata, and a user ID), and calls `shutdown()` in a `finally` block to flush spans. Verified with `ruff format`, `ruff check`, `cookbook/scripts/check_cookbook_pattern.py`, and a module import against `confident-trace==0.1.3` in `.venvs/demo`.

**Result:** Static checks and import pass. Ran end to end with `CONFIDENT_API_KEY` and `OPENAI_API_KEY` set: both agent runs completed, tool and model calls executed, and span batches were accepted by the Confident AI collector with HTTP 200. Note that `CONFIDENT_OTEL_ENDPOINT` must match the project's region; a US project key against the EU endpoint returns 401 on export.

---
