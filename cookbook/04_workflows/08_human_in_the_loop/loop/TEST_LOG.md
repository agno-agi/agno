# Loop checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### loop_confirmation.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/loop/loop_confirmation.py` from the repository root.

**Result:** Approval split ten items into batches. Declining skipped the entire loop.

---

### loop_confirmation_streaming.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/loop/loop_confirmation_streaming.py` from the repository root.

**Result:** The stream paused before the loop. Approval left zero items and rejection skipped all batches. Both streams finished with the report.

---

### loop_iteration_review.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/loop/loop_iteration_review.py` from the repository root.

**Result:** Ran the revision and review loop against scripted editor responses and terminal answers.

---
