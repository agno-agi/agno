# Error checks

## 28 December 2026 · Local checks

Temporary data and local Python steps. No model calls.

### error_retry_skip.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/error/error_retry_skip.py` from the repository root.

**Result:** The first stock lookup failed. A retry produced 12 notebooks and a skip finished without a count.

---

### error_retry_skip_streaming.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/error/error_retry_skip_streaming.py` from the repository root.

**Result:** The failed step emitted StepError. The resumed stream completed after both retry and skip. Only retry produced a count.

---
