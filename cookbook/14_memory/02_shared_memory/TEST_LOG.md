# Shared memory checks

## 28 December 2026 · Offline execution

External services and model responses were simulated.

### concurrent_profiles.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/02_shared_memory/concurrent_profiles.py` in isolation.

**Result:** Concurrent follow-ups retained separate profiles. Injected introduction and follow-up failures both surfaced.

---

### research_preferences.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/02_shared_memory/research_preferences.py` in isolation.

**Result:** The researcher received the interviewer's saved preference and searched a local article fixture.

---

### shared_trip_plan.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/02_shared_memory/shared_trip_plan.py` in isolation.

**Result:** The editor and planner received the saved preference and different prior response IDs.

---

### user_profiles.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/02_shared_memory/user_profiles.py` in isolation.

**Result:** Each weekend prompt received only its own user's stored hobby.

---
