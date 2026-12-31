# Condition checks

## 28 December 2026 · Local checks

Temporary data and local Python steps. No model calls.

### condition_user_decision.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/condition/condition_user_decision.py` from the repository root.

**Result:** Verified the topic breakdown and fallback total with local ticket data, plus skip and cancellation choices.

---

### condition_on_error.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/condition/condition_on_error.py` from the repository root.

**Result:** A retry found eight seats. A manual skip finished without a count. Automatic skip retained the failed step and finished the report. The fail policy raised the timeout.

---
