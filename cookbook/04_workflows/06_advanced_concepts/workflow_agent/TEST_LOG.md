# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/workflow_agent

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [basic_workflow_agent.py](basic_workflow_agent.py)

**PASS** · All four modes sent prior story context on the follow-up. The fixture invoked the workflow once per conversation. A simulated HTTP 400 stopped all four modes before a second request. The nonstreaming workflow reported completion despite the agent error. The streaming modes ended with empty content.

---

Generated: 2026-02-08 16:39:09

### basic_workflow_agent.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 120s).

**Result:** Timed out after 120s. DEBUG ********************** TOOL METRICS **********************

---

### workflow_agent_with_condition.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 120s).

**Result:** Executed successfully. Completed in 13.5s

---
