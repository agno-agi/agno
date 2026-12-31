# Agents checks

## 28 December 2026 · Offline execution

External services and model responses were simulated.

### agentic_memory.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/01_agents/agentic_memory.py` in isolation.

**Result:** Tool calls added painting, changed it to drawing and deleted that memory. The final list was empty.

---

### automatic_memory.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/01_agents/automatic_memory.py` in isolation.

**Result:** The second prompt included the saved hiking hobby only in the default mode. Both modes saved the soccer correction.

---

### sports_preferences.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/01_agents/sports_preferences.py` in isolation.

**Result:** Both capture requests included the name omission instruction. Actual model compliance remains untested.

---

### travel_tools.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/01_agents/travel_tools.py` in isolation.

**Result:** The trip reached the second request through memory tools. The delete tool was absent. Search used a fixture.

---
