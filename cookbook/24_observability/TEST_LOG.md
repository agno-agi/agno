# Verification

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
