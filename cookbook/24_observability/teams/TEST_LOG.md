# Verification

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

**Result:** Imported `langfuse_via_openinference_team.py` without side effects and exercised
the default synchronous path with a real Team, substitute tracing components
and a stand-in for the model-backed request. The async path, model output
and trace delivery remain unverified.

## Earlier checks

Paths below reflect the new folder names.

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/24_observability/teams --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations. Runtime execution of individual cookbook scripts was not performed in this pass.

---
