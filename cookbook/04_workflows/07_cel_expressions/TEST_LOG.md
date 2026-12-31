# CEL workflow tests

## 28 December 2026 · Local replay

**PASS** · Ran all fourteen CEL examples with local inputs and checked the resulting branches, loop exits and route selections.

## Earlier results

**PASS** in development and demo with local cel-python 0.5.0 supplied to the test process. All 14 examples ran twice with network access blocked. Without the optional dependency each script gave the installation hint.

See [conditions](./condition/TEST_LOG.md), [loops](./loop/TEST_LOG.md) and [routers](./router/TEST_LOG.md) for individual results.

## Previous results

Generated: 2026-02-08 16:39:09

### condition/cel_additional_data.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ┃ • Check for typos and grammatical errors. ┃

---

### condition/cel_basic.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 1.5s

---

### condition/cel_previous_step.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. DEBUG My API returns 500 errors when I send POST requests with JSON payloads.

---

### condition/cel_previous_step_outputs.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. ┃ • Implement robust error handling mechanisms within automated systems to ┃

---

### condition/cel_session_state.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ┃ previously. Understanding the specific error message can help us target ┃

---

### loop/cel_compound_exit.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. - **Accountability**: Determining liability when AI systems make errors in

---

### loop/cel_content_keyword.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 1.5s

---

### loop/cel_iteration_limit.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 6.0s

---

### loop/cel_step_outputs_check.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 10.9s

---

### router/cel_additional_data_route.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 1.8s

---

### router/cel_previous_step_route.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. DEBUG My API keeps returning 503 errors.

---

### router/cel_session_state_route.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 10.1s

---

### router/cel_ternary.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 5.9s

---

### router/cel_using_step_choices.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ┃ error correction, and fault-tolerant systems are crucial for realizing ┃

---
