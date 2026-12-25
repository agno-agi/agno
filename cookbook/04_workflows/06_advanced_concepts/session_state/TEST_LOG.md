# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/session_state

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [rename_session.py](rename_session.py)

**PASS** · Generated and custom names printed in order without a model call.

---

## 2026-12-24 — Offline verification

**Status:** PASS in both development and demo environments.

The commands below identify the runs replayed from the repository root. Each script was imported without credentials and run with temporary state and outbound connections blocked. OpenAI responses and interactive input were simulated. Agno executed the workflows, steps and tools. No paid calls were made. Model quality and live service access remain unverified.

| Replayed command | Observed result |
| --- | --- |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/rename_session.py` | PASS. An outline was created, the generated name included Draft outline and the custom name was read back. |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_function.py`<br>`python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_function.py --stream` | PASS. Both modes retained the two topics in order, including the second streamed calendar entry. |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/job_application_tracker.py` | PASS. Both structured records passed through save and list tools. The second list contained both roles and statuses. |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_condition.py` | PASS. The same session got one welcome and then a direct reply instruction. A fresh session restored the welcome. Both questions arrived intact. |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_router.py`<br>`python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_router.py --tasks` | PASS. The selector retained Technical, then switched to Friendly. The local task route added two tasks and completed one, leaving Review. |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/state_with_agent.py` | PASS. Four requested tool edits produced milk, then milk and bread, then bread, then an empty list. |
| `python cookbook/04_workflows/06_advanced_concepts/session_state/state_with_team.py` | PASS. The team assigned Proofread to Kai. The agent updated it to Sam and complete. The final team tool removed the in-memory task. |

## Earlier runs

Generated: 2026-02-08 16:39:09

### rename_session.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Exited with code 1. AttributeError: 'NoneType' object has no attribute 'session_data'

---

### state_in_condition.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 3.2s

---

### state_in_function.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new sync OpenAI client for model gpt-5.6-luna

---

### state_in_router.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. - Useful large-scale quantum computing likely requires **quantum error

---

### state_with_agent.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Final workflow session state: {'shopping_list': []}

---

### state_with_team.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG [ERROR] Step 'Write Tests' not found in the list

---

### job_application_tracker.py

**Status:** PASS

**Description:** Executed with `.venv/bin/python` (three sync runs).

**Result:** Extracted three applications via output_schema; the tracker agent saved each through the save_application tool and listed them with the list_applications tool, so the tracker grew 1 -> 2 -> 3 across runs. Re-read in a fresh process returned the same records, confirming SqliteDb persistence.

---
