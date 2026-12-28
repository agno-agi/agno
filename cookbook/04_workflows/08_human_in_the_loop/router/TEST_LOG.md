# Router checks

## 28 December 2026 · Local checks

Temporary data and local Python steps. No model calls.

### router_user_selection.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/router/router_user_selection.py` from the repository root.

**Result:** Verified ticket routing using the total and peak choices, including event streaming.

---

### router_multi_selection.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/router/router_multi_selection.py` from the repository root.

**Result:** The output reflected the selected edit order.

---

### router_nested_choices.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/router/router_nested_choices.py` from the repository root.

**Result:** The title ran one step. The listing added Saturday at 10 am in the reading room. An invalid choice stopped with usage guidance.

---

### router_confirmation.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/router/router_confirmation.py` from the repository root.

**Result:** Checked the invoice route and declining before routing.

---

### router_output_review.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/router/router_output_review.py` from the repository root.

**Result:** Exercised approval, rerouting and cancellation on sample library notices.

---
