# Integrations — Test Log

## 28 December 2026 · Five integration guides

**PASS** All 20 Python files passed the pattern check, Ruff and import checks in development and demo with network access blocked. The five guides cover every script. Seven regression tests passed in development with SurrealDB 2.0.0. See the service logs for simulated providers and live checks still outstanding.

## How to repeat the checks

Run from the repository root with the development environment activated.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive
ruff check cookbook/92_integrations
ruff format --check cookbook/92_integrations
python -m pytest -q cookbook/scripts/tests/test_integration_examples.py
```

The embedded database tests require `surrealdb==2.0.0`. The preview tests run without provider clients. Record any live checks separately in the service’s test log.

- Use a private Discord channel. Check a reply and a follow-up in the same thread, then stop the bot.
- For Parallel, check AgentOS at `/config` before asking a question. Cancel any recurring monitor you create for a test.
- Use sample profiles in an isolated database when testing SurrealDB with `--server`.
- Keep Notary in preview mode unless you intend to publish permanently.
- Use fictional requests with Scenario and check the judge’s feedback.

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
