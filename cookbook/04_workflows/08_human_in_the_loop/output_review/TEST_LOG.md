# Output review checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### basic_output_review.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/output_review/basic_output_review.py` from the repository root.

**Result:** An approval printed the Monday preview. A rejection cancelled it.

---

### edit_output.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/output_review/edit_output.py` from the repository root.

**Result:** Tested approval, replacement text, blank edits and rejection. The replacement reached the preview.

---

### output_review_with_retry.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/output_review/output_review_with_retry.py` from the repository root.

**Result:** Feedback appeared in the second draft. Repeated rejection stopped after the fourth draft.

---

### conditional_output_review.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/output_review/conditional_output_review.py` from the repository root.

**Result:** A short message skipped review. A long message paused and passed feedback to its revision. Repeated rejections stopped after two retries.

---

### full_review_cycle.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/output_review/full_review_cycle.py` from the repository root.

**Result:** Approval sent the plan to the writer. Retry requested a tire repair exercise before writing. Cancellation made only the planner request.

---
