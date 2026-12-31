# Stop a loop with CEL

Offline verification in both development and demo with network access blocked. Each script ran twice with cel-python 0.5.0 loaded from the local wheel cache. Without that dependency each displayed an installation hint.

### cel_compound_exit.py

**Status:** PASS

**Description:** Require two successful passes before stopping a review loop.

**Result:** Watch for two word counts and two reviews. The exit expression combines successful execution with the iteration count.

---

### cel_content_keyword.py

**Status:** PASS

**Description:** Edit a draft until the latest result contains a completion marker.

**Result:** The second edit ends with `DONE`, which stops the loop before it reaches its limit.

---

### cel_iteration_limit.py

**Status:** PASS

**Description:** End a writing loop after two passes despite a higher iteration limit.

**Result:** Compare the two printed drafts. The iteration check stops the loop after the second version.

---

### cel_step_outputs_check.py

**Status:** PASS

**Description:** Stop when a named review step approves a draft.

**Result:** Watch the review change from a missing date to approval. The archive runs last, so the expression looks up the review by name.

---
