# Select a route with CEL

Offline verification in both development and demo with network access blocked. Each script ran twice with cel-python 0.5.0 loaded from the local wheel cache. Without that dependency each displayed an installation hint.

### cel_additional_data_route.py

**Status:** PASS

**Description:** Select a message format by passing a route in additional_data.

**Result:** Each route names a step. Compare the same release note formatted as an email, a blog post and a short update.

---

### cel_previous_step_route.py

**Status:** PASS

**Description:** Choose a support desk from the output of a named classifier.

**Result:** The classifier selects billing, technical support or a fallback. Look for three different follow-up requests.

---

### cel_session_state_route.py

**Status:** PASS

**Description:** Use a session_state preference to switch between brief and detailed reports.

**Result:** The same prompt yields a brief order count and a more detailed delivery report when the style changes.

---

### cel_ternary.py

**Status:** PASS

**Description:** Choose video or image instructions with a CEL ternary expression.

**Result:** Compare the video and image requests. The selector picks a duration check or a dimensions check.

---

### cel_using_step_choices.py

**Status:** PASS

**Description:** Choose between short and detailed replies by position in step_choices.

**Result:** Check the printed step names. Reordering the choices would change which one each index selects.

---
