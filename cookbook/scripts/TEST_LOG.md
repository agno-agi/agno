# Cookbook tooling checks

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
| [08_company_os/01_getting_started/company_details/company_details.py](../08_company_os/01_getting_started/company_details/company_details.py) | PASS | PASS |
| [08_company_os/01_getting_started/plan_release.py](../08_company_os/01_getting_started/plan_release.py) | PASS | PASS |
| [08_company_os/02_goals/manage_goals.py](../08_company_os/02_goals/manage_goals.py) | PASS | PASS |
| [08_company_os/02_goals/cascading_archive.py](../08_company_os/02_goals/cascading_archive.py) | PASS | PASS |
| [08_company_os/03_projects/manage_projects.py](../08_company_os/03_projects/manage_projects.py) | PASS | PASS |
| [08_company_os/04_tasks/task_handoff.py](../08_company_os/04_tasks/task_handoff.py) | PASS | PASS |
| [08_company_os/04_tasks/work_without_a_goal.py](../08_company_os/04_tasks/work_without_a_goal.py) | PASS | PASS |
| [08_company_os/05_sources/heartbeat.py](../08_company_os/05_sources/heartbeat.py) | PASS | PASS |
| [08_company_os/08_attention/review_proposals.py](../08_company_os/08_attention/review_proposals.py) | PASS | PASS |
| [08_company_os/09_files/company_file_tree.py](../08_company_os/09_files/company_file_tree.py) | PASS | PASS |
| [08_company_os/09_files/manage_playbook.py](../08_company_os/09_files/manage_playbook.py) | PASS | PASS |
| [08_company_os/09_files/resolve_edit_conflict.py](../08_company_os/09_files/resolve_edit_conflict.py) | PASS | PASS |
| [14_memory/memory_manager/01_standalone_memory.py](../14_memory/memory_manager/01_standalone_memory.py) | PASS | PASS |
| [14_memory/memory_manager/04_memory_search.py](../14_memory/memory_manager/04_memory_search.py) | PASS | PASS |
| [06_coding_agents/06_sandbox/docker/checkpoint_files.py](../06_coding_agents/06_sandbox/docker/checkpoint_files.py) | PASS | PASS |

---

### [Tooling tests](tests/) · 2026-12-25

**Status:** PASS on Python 3.10.16.

**Description:** Ran `python -m pytest -q scripts/tests` from the cookbook
directory in a clean export with offline dependencies and network access
blocked.

**Result:** All 368 tests passed, including the runner, pattern and index checks.
