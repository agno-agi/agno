# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/history

## 2026-12-24 — Offline verification

**Status:** PASS in both development and demo environments.

The commands below identify the runs replayed from the repository root. Each script was imported without credentials and run with temporary state and outbound connections blocked. OpenAI responses and interactive input were simulated. Agno executed the workflows, steps and tools. No paid calls were made. Model quality and live service access remain unverified.

| Replayed command | Observed result |
| --- | --- |
| `python cookbook/04_workflows/06_advanced_concepts/history/continuous_execution.py` | PASS. The second request included the first question and answer. |
| `python cookbook/04_workflows/06_advanced_concepts/history/history_in_function.py` | PASS. The first prompt requested an introduction. A case-insensitive match forwarded the prior draft and fresh notes. |
| `python cookbook/04_workflows/06_advanced_concepts/history/intent_routing_with_history.py` | PASS. Technical, Billing and General ran in order. The billing prompt included the original login problem. |
| `python cookbook/04_workflows/06_advanced_concepts/history/step_history.py`<br>`python cookbook/04_workflows/06_advanced_concepts/history/step_history.py --newsletter` | PASS. Both cooks received history. With the newsletter option, only the editor received history. |

## Earlier runs

Generated: 2026-02-08 16:39:09

### continuous_execution.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. Student :

---

### history_in_function.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. Content Manager :

---

### intent_routing_with_history.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. - 'I'm getting an error message'

---

### step_history.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. fit their needs.

---
