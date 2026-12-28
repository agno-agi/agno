# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/04_teams/langfuse_team.py` | PASS | Sync and async modes produced team and model spans. The scripted leader answered directly. |
| `python cookbook/24_observability/04_teams/maxim_team.py` | PASS | The two-turn conversation reused the previous response ID and stopped at quit. The scripted leader answered directly. |
| `python cookbook/24_observability/04_teams/traceloop_team.py` | PASS | The leader delegated to both members and passed the researcher’s result to the writer. |

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** The team exporter constructed a request to the Langfuse OTLP trace endpoint
with the expected Basic header and ingestion version 4. The HTTP request was
intercepted before transmission. No model or live exporter ran.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability --recursive
```

**Result:** Imported `langfuse_team.py` without side effects and exercised
the default synchronous path with a real Team, substitute tracing components
and a stand-in for the model-backed request. The async path, model output
and trace delivery remain unverified.

## Earlier checks

Paths below reflect the new folder names.

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability/04_teams --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations. Runtime execution of individual cookbook scripts was not performed in this pass.

---
