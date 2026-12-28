# Timeout checks

## 28 December 2026 · Local checks

Temporary data and local Python steps. No model calls.

### hitl_timeout.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/timeout/hitl_timeout.py` from the repository root.

**Result:** After six seconds the unanswered output review had expired. Continuation approved the Thursday lunch preview.

---

### confirmation_timeout.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/timeout/confirmation_timeout.py` from the repository root.

**Result:** After three seconds the two-second deadline had passed. Continuation skipped badges and completed registration.

---
