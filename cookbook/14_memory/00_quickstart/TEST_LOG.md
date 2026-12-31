# Quickstart checks

## 28 December 2026 · Offline execution

External services and model responses were simulated.

### edit_profile.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/00_quickstart/edit_profile.py` in isolation.

**Result:** The two initial records became a single corrected name after a targeted edit and deletion.

---

### reopen_profile.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/00_quickstart/reopen_profile.py` in isolation.

**Result:** Fresh SQLite connections retrieved the right record and rejected a second user. The Redis adapter used fakeredis. Missing URLs for PostgreSQL, MongoDB and Redis stopped before connecting.

---
