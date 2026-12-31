# 07_super_agent/01_building checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### build_agents.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/01_building/build_agents.py` from the repository root.

**Result:** The manager route returned 200. Verified the registered model, three functions and calculator. Multiplying 0.15 by 240 returned 36. No live agent creation.

---

### source_and_docs.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/01_building/source_and_docs.py` from the repository root.

**Result:** The workspace tool read goals.py from the quickstart. A request for a sibling directory’s script did not return its source. No hosted documentation calls.

---

### delegate_review.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/01_building/delegate_review.py codex` and repeat with `claude` from the repository root.

**Result:** Ran both reviewer arguments with a scripted manager and intercepted SDK calls. Both engineers appeared in discovery. Each selected engineer received the caller identity, a session and a copy containing shipping.py and orders.json. Both temporary projects were removed.

---
