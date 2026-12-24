# Test Log: 04_workflows/01_basic_workflows/02_step_with_function

## 2026-12-24 — Offline verification

**Status:** PASS in both development and demo environments.

The commands below identify the runs replayed from the repository root. Each script was imported without credentials and run with temporary state and outbound connections blocked. OpenAI responses and interactive input were simulated. Agno executed the workflows, steps and tools. No paid calls were made. Model quality and live service access remain unverified.

| Replayed command | Observed result |
| --- | --- |
| `python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_additional_data.py`<br>`python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_additional_data.py --async` | PASS. Both modes sent the topic, research, audience and priority to the planner. The streamed plan appeared once. |

## Earlier runs

> Tests not yet run. Run each file and update this log.

### step_with_additional_data.py

**Status:** PENDING

**Description:** Runs step_with_additional_data.py and validates expected behavior.

---

### step_with_class.py

**Status:** PENDING

**Description:** Runs step_with_class.py and validates expected behavior.

---

### step_with_function.py

**Status:** PENDING

**Description:** Runs step_with_function.py and validates expected behavior.

---
