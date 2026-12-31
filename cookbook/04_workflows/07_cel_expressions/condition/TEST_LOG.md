# Choose a branch with CEL

Offline verification in both development and demo with network access blocked. Each script ran twice with cel-python 0.5.0 loaded from the local wheel cache. Without that dependency each displayed an installation hint.

### cel_additional_data.py

**Status:** PASS

**Description:** Compare the same ticket at two priorities using additional_data.

**Result:** The same checkout issue goes to the priority queue at 8 and the standard queue at 2.

---

### cel_basic.py

**Status:** PASS

**Description:** Route a ticket by looking for the word urgent in the input.

**Result:** Look for two destinations, the on-call desk for an urgent request and the help desk for a routine one.

---

### cel_previous_step.py

**Status:** PASS

**Description:** Route a support ticket using the previous step’s classification.

**Result:** The classifier runs before the condition. Its result sends one ticket to engineering and one to the service desk.

---

### cel_previous_step_outputs.py

**Status:** PASS

**Description:** Check a named step’s result before adding a review to a draft.

**Result:** The draft follows the research step. CEL still reads the earlier research result and requests a source check only for the unverified date.

---

### cel_session_state.py

**Status:** PASS

**Description:** Count retries in one session and reset the counter after escalation.

**Result:** Runs one through three schedule retries. The fourth escalates and resets the count so the fifth starts at one again.

---
