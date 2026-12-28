# Cookbook tooling checks

## 28 December 2026 · Clean checkout and CLI error messages

**PASS** Ran `ruff check .` and `python -m pytest -q scripts/tests` from a clean export of the staged cookbook on Python 3.10 with GitHub Actions terminal settings. 595 tests passed and 8 skipped for optional dependencies. The shipping project and SDK setup samples were present. The runner reported the preview option and rejected malformed batches without executing a script. All 156 tests in the four affected test files passed on Python 3.12.

## 28 December 2026 · Guide path changes

**PASS** 137 documentation, runner and index tests passed. The local batch selected the relocated role example. All 174 non-initializer documentation scripts passed pattern checks.

## 28 December 2026 · Guide coverage

**PASS** 137 documentation, index and runner tests passed. The guide coverage test checks the landing page, index, README and test log for the public examples. The pinned snapshot has 3,338 distinct page URLs.

## 28 December 2026 · Telegram settings and local role check

**PASS** 136 documentation, index and runner tests passed. The six Telegram examples rejected development mode, missing tokens and missing secrets before opening storage. The role example allowed support and blocked internal access. The dry run selected it for the local batch.

## 28 December 2026 · Documentation setup

**PASS** 112 offline documentation, model and index tests passed. Checked read-only workspace tools, server launch guards and the shared AgentOS guide path.

## 28 December 2026 · Search examples

**PASS** 131 framework, generator and runner tests passed. The search tests checked source URLs, the three-result limit and empty results without connecting to a provider.

## 28 December 2026 · Station board replay

**PASS** 129 framework, generator and runner tests passed. The local batch selected the LangGraph station board on a dry run. The replay regression checked both output and replacement of the original message.

## 28 December 2026 · Framework checks

**PASS** 99 framework and index tests passed. The reviewers use the sample project and the mixed launcher asks Uvicorn to serve on loopback only.

## 28 December 2026 · Integration previews

**PASS** 133 integration, documentation index and runner tests passed with embedded SurrealDB 2.0.0. The local batch selects the Parallel preview. The Notary preview is tested directly because the same script also contains a paid model call behind --publish.

## 28 December 2026 · Parallel monitor preview

**PASS** All six tests in [test_integration_examples.py](tests/test_integration_examples.py) passed. Preview made no client even with a key. Each explicit action selected only the requested toolkit method. A recursive batch preview selected only the local [monitor preview](../92_integrations/parallel/competitive_intel_monitor.py).

## 28 December 2026 · SurrealDB examples

**PASS** The two [embedded memory tests](tests/test_integration_examples.py) passed with the cached SurrealDB 2.0.0 client in development Python. Both ran with no model credentials.

## 28 December 2026 · MCP service previews

**PASS** [test_tool_examples.py](tests/test_tool_examples.py) verified that the Magic Hour preview works even with credentials set and no MCP client. Four invalid flag combinations failed before connection. A simulated x402scan session checked that discovery requires explicit opt-in. All 118 focused tool and documentation index tests passed.

## 28 December 2026 · Trip forms

**PASS** [test_tool_examples.py](tests/test_tool_examples.py) checked the two required fields, the minimum stay, continued state and refusal. All 112 focused tool and documentation index tests passed in development Python.

## 28 December 2026 · Toolkit hooks

**PASS** The eight new cases in [test_tool_examples.py](tests/test_tool_examples.py) exercised protected and allowed IDs for both toolkit operations with synchronous and asynchronous hooks. All passed along with the index checks and argument-rewrite caching regression.

## 28 December 2026 · Tool catalog checks

**PASS** The six tests in [test_tool_examples.py](tests/test_tool_examples.py) passed. The recursive tools batch dry run selected [direct_invocation.py](../91_tools/building_tools/direct_invocation.py) and skipped 308 other files. The documentation index checks and the updated 60db tests passed in development Python.

### [OpenAI documentation links](tests/test_generate_docs_index.py) · 2026-12-28

**PASS** — Checked the exact file aliases for the merged first request and service tier, the older reasoning path and the pinned index.

### [Model catalog](tests/test_model_examples.py) · 2026-12-28

**PASS** — The catalog links to each guide and a first script for each runnable folder. Six Groq and Mistral commands printed help with their provider modules unavailable. OpenAI Decisions accepted a refused optional field only when requested and used one request per mode. A Jev guardrail blocked a blank post before the model request, stored all three attempts and removed its temporary session directory. Both runner previews used `--dry-run` and selected [basic.py](../90_models/openai/responses/basic.py) only with `--include-models`. No live requests.

### [cookbook_runner.py](cookbook_runner.py) · 2026-12-25

**Status:** PASS in development and demo Python 3.12.

**Description:** Ran the following commands on a temporary copy with an empty
home directory, credentials removed and external connections blocked. Each
run used the corresponding interpreter for all children.

```bash
python cookbook/scripts/cookbook_runner.py cookbook -r --list
python cookbook/scripts/cookbook_runner.py cookbook -r --batch --concurrency 2 --timeout-seconds 60
```

**Result:** Both previews matched all 16 local entries in [batch.txt](batch.txt).
All 16 passed in each environment with no timeouts or network attempts. The
five model entries stayed out of the batch. This checks selection and process
results. Each lesson's own test log covers its behavior.

| Script | Development | Demo |
| --- | --- | --- |
| [07_super_agent/00_quickstart/diagnostics.py](../07_super_agent/00_quickstart/diagnostics.py) | PASS | PASS |
| [08_company_os/00_quickstart/company_details/company_details.py](../08_company_os/00_quickstart/company_details/company_details.py) | PASS | PASS |
| [08_company_os/00_quickstart/plan_release.py](../08_company_os/00_quickstart/plan_release.py) | PASS | PASS |
| [08_company_os/01_goals/manage_goals.py](../08_company_os/01_goals/manage_goals.py) | PASS | PASS |
| [08_company_os/01_goals/cascading_archive.py](../08_company_os/01_goals/cascading_archive.py) | PASS | PASS |
| [08_company_os/02_projects/manage_projects.py](../08_company_os/02_projects/manage_projects.py) | PASS | PASS |
| [08_company_os/03_tasks/task_handoff.py](../08_company_os/03_tasks/task_handoff.py) | PASS | PASS |
| [08_company_os/03_tasks/work_without_a_goal.py](../08_company_os/03_tasks/work_without_a_goal.py) | PASS | PASS |
| [08_company_os/04_sources/heartbeat.py](../08_company_os/04_sources/heartbeat.py) | PASS | PASS |
| [08_company_os/07_attention/review_proposals.py](../08_company_os/07_attention/review_proposals.py) | PASS | PASS |
| [08_company_os/08_files/company_file_tree.py](../08_company_os/08_files/company_file_tree.py) | PASS | PASS |
| [08_company_os/08_files/manage_playbook.py](../08_company_os/08_files/manage_playbook.py) | PASS | PASS |
| [08_company_os/08_files/resolve_edit_conflict.py](../08_company_os/08_files/resolve_edit_conflict.py) | PASS | PASS |
| [14_memory/00_quickstart/edit_profile.py](../14_memory/00_quickstart/edit_profile.py) | PASS | PASS |
| [14_memory/03_memory_manager/search_memories.py](../14_memory/03_memory_manager/search_memories.py) | PASS | PASS |
| [06_coding_agents/06_sandbox/docker/checkpoint_files.py](../06_coding_agents/06_sandbox/docker/checkpoint_files.py) | PASS | PASS |

---

### [Tooling tests](tests/) · 2026-12-25

**Status:** PASS on Python 3.10.16.

**Description:** Ran `python -m pytest -q scripts/tests` from the cookbook
directory in a clean export with offline dependencies and network access
blocked.

**Result:** All 368 tests passed, including the runner, pattern and index checks.
