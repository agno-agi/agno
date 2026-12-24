# Integrations — Test Log

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** Rechecked the Parallel app configuration in process and exercised Discord
client setup and the Claude comparison with test inputs. No network requests
were allowed. See the individual folders for the checks and limits.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive
```

**Result:** All 15 examples passed the recursive cookbook checker and Ruff. Fourteen
CLI imports created no files and left environment variables unchanged. The
AgentOS app created an empty local `tmp/` directory and served `/config`
in process. Service calls and model responses were replaced for entry-point
checks. See the [Discord](discord/TEST_LOG.md), [Parallel](parallel/TEST_LOG.md)
and [SurrealDB](surrealdb/TEST_LOG.md) logs.

## Earlier checks

Paths below reflect the new folder names.

Per-folder results live in each subdirectory's `TEST_LOG.md`
(`parallel/TEST_LOG.md`, `surrealdb/TEST_LOG.md`).

### check_cookbook_pattern.py

**Status:** PENDING

**Description:** Structure validation for `cookbook/92_integrations`
(`.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive`).

**Result:** To be re-run once the Parallel showcase lands.

---
