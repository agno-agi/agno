# TEST_LOG for cookbook/04_workflows/01_basic_workflows

## 28 December 2026 · Local replay

**PASS** · All ten scripts were exercised offline, including the CSV attachment, function scheduling, a custom step with metadata and an in-process server. The previous command paths below now point to the current lessons.

## Earlier results

Generated: 2026-02-08 16:39:09

### ../00_quickstart/release_notes.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new sync OpenAI client for model gpt-5.6-luna

---

### ../00_quickstart/filter_changes.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG ********************** TOOL METRICS **********************

---

### ../00_quickstart/release_checklist.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new async OpenAI client for model gpt-5.6-luna

---

### sequences/workflow_using_steps_nested.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Exited with code 1. ImportError: `exa_py` not installed. Please install using `pip install exa_py`

---

### sequences/workflow_with_file_input.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ┃ Double-check for any typos or errors. ┃

---

### sequences/workflow_with_session_metrics.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG ********************** TOOL METRICS **********************

---

### custom_steps/step_with_additional_data.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Added RunOutput to Team Session

---

### custom_steps/step_with_class.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new sync OpenAI client for model gpt-5.6-luna

---

### custom_steps/step_with_function.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. due to a connection error. While I can't directly fetch the stories at the

---

### function_workflows/function_workflow.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new sync OpenAI client for model gpt-5.6-luna

---
