# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/05_workflows/langfuse_workflow.py` | PASS | The EU exporter received trace headers. Four steps gave 13 spans. Skipping verification gave 10 and removed the fact-check step. |
| `python cookbook/24_observability/05_workflows/phoenix_workflow.py` | PASS | The registered project received four steps and 13 spans in memory. Skipping verification gave three steps and 10 spans. |
| `python cookbook/24_observability/05_workflows/traceloop_workflow.py` | PASS | The SDK received the application name and the decorator wrapped the model call. |

## 2026-12-25 · Local trace checks

Both development and demo environments passed credential-free imports and offline runs with simulated model responses. OpenInference recorded real spans in memory. Phoenix registration and OTLP export were replaced locally. No dashboard, market data, search or live service was tested.

### phoenix_workflow.py

**Status:** PASS (offline)

**Description:** Run the four workflow stages with Phoenix registration intercepted.

**Result:** Missing key and endpoint checks fired first. With test settings, 13 spans shared a trace, including the fact check between summary and writing.

---

### langfuse_workflow.py

**Status:** PASS (offline)

**Description:** Run the same workflow with a local exporter in place of Langfuse.

**Result:** The script selected the EU endpoint and ingestion version 4. One trace contained 13 spans covering research, summary, fact checking and writing. Agent and model spans were siblings under each streamed step.

---

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** Captured the Langfuse OTLP request before transmission and checked version 4
and Basic authentication. The Phoenix workflow refused missing settings.
With test values, Phoenix OTEL 0.9.2 read the expected bearer token and
collector endpoint. Registration and workflow execution were replaced.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability --recursive
```

**Result:** Both workflow examples imported without side effects. Constructed the
research, summary, conditional fact check and writing steps with substitutes
for exporter initialization and the workflow request. No external calls were
made. Model behavior, branch execution and trace delivery remain unverified.

## Earlier checks

Paths below reflect the new folder names.

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability/05_workflows --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations. Runtime execution of individual cookbook scripts was not performed in this pass.

---
