# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/structured_io

## 2026-12-24 — Offline verification

**Status:** PASS in both development and demo environments.

The commands below identify the runs replayed from the repository root. Each script was imported without credentials and run with temporary state and outbound connections blocked. OpenAI responses and interactive input were simulated. Agno executed the workflows, steps and tools. DDGS news results were simulated. Image access and live news were not tested. No paid calls were made. Model quality and live service access remain unverified.

| Replayed command | Observed result |
| --- | --- |
| `python cookbook/04_workflows/06_advanced_concepts/structured_io/input_schema.py` | PASS. A dictionary, model and JSON string produced valid briefs. Zero sources, missing fields, invalid JSON and absent input raised validation errors. |
| `python cookbook/04_workflows/06_advanced_concepts/structured_io/image_input.py` | PASS. The SDK request contained the image URL. The second step received the description and called the news tool with a simulated DDGS response. No image was fetched. |
| `python cookbook/04_workflows/06_advanced_concepts/structured_io/pydantic_input.py` | PASS. The first step passed the topic, audience and focus areas to the planner. |
| `python cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_agent.py` | PASS. The second and third requests included the preceding validated findings and strategy. The final plan rendered as structured output. |
| `python cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_function.py` | PASS. The analysis step read typed evidence. The final step read the typed report and displayed the count. |
| `python cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_team.py` | PASS. Both team leaders delegated to their respective members. The second team received validated evidence and returned the final plan. |

## Earlier runs

Generated: 2026-02-08 16:39:09

### image_input.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 22.9s

---

### input_schema.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG ********************** TOOL METRICS **********************

---

### pydantic_input.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. ddgs.exceptions.DDGSException: No results found.

---

### structured_io_agent.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. /Users/ab/conductor/workspaces/agno/colombo/cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_agent.py:65: PydanticDeprecatedSince20: `min_items` is deprecated and will be removed, use `min_length` i

---

### structured_io_function.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. /Users/ab/conductor/workspaces/agno/colombo/cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_function.py:83: PydanticDeprecatedSince20: `min_items` is deprecated and will be removed, use `min_length

---

### structured_io_team.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. /Users/ab/conductor/workspaces/agno/colombo/cookbook/04_workflows/06_advanced_concepts/structured_io/structured_io_team.py:65: PydanticDeprecatedSince20: `min_items` is deprecated and will be removed, use `min_length` in

---
