# Verification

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
