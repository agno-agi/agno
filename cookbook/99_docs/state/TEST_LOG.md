# State guide checks

### state_in_instructions.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Use state in instructions. Run `python cookbook/99_docs/state/state_in_instructions.py`.

**Result:** The model request included Maya from the template. The sample greeting streamed to the terminal. Ran twice per environment with the SDK and simulated model responses in development and demo.

---

### change_state_on_run.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Provide a profile on the first turn. Run `python cookbook/99_docs/state/change_state_on_run.py`.

**Result:** The second requests contained the correct names and ages loaded from SQLite. Leo’s follow-up had no trace of Maya’s name. Ran twice per environment with the SDK and simulated model responses in development and demo.

---

### overwrite_session_state.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Replace stored state. Run `python cookbook/99_docs/state/overwrite_session_state.py`.

**Result:** The first stored record contained potatoes. The second contained only the pickup time. Ran twice per environment with the SDK and simulated model responses in development and demo.

---
