# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/history

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [step_history.py](step_history.py)

**PASS** · Both meal steps received the previous input. In newsletter mode only the editor received it.

### [intent_routing_with_history.py](intent_routing_with_history.py)

**PASS** · The second request reached Billing with the earlier Plus plan context.

### [continuous_execution.py](continuous_execution.py)

**PASS** · The second tutor prompt included the earlier question and exercise.

### [multi_purpose_cli.py](multi_purpose_cli.py)

**PASS** · Each topic accepted two questions and exit. Both second-turn agents received the previous input and final output.

### [history_in_function.py](history_in_function.py)

**PASS** · Repeating the topic sent the first draft and a follow-up instruction to the writer.

### [weekly_meals.py](weekly_meals.py)

**PASS** · The first meal had no history. The second request included the earlier meal and vegetarian preference in the agent context. A simulated provider rejection surfaced as an error.

---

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
