# Test Log: 04_workflows/01_basic_workflows/02_step_with_function

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [step_metadata.py](step_metadata.py)

**PASS** · High priority and normal fallback both printed.

### [streaming_agentos.py](streaming_agentos.py)

**PASS** · An in-process AgentOS POST returned HTTP 200, streamed agent content and completed. Checked host and port without opening a listener.

---

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked. Model calls used scripted responses.

### [step_with_function.py](step_with_function.py)

**PASS** Three modes sent the topic and data columns to the writer. Simulated provider rejections surfaced in all three.

### [step_with_class.py](step_with_class.py)

**PASS** The default selected two Python titles. A limit of one and an asynchronous limit of three changed the count without including SQL.

---

## Earlier checks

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

### step_with_function.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the teaching plan in sync, stream and async modes.

**Result:** All modes passed the research notes to the model and printed its simulated response. Verified with the development and demo interpreters with external connections blocked.

---
