# Workflow tests

Offline verification in development and demo used isolated temporary directories, keyless imports and blocked network access. Model examples used scripted OpenAI Responses transports. Each surfaced a simulated provider failure. No live model behavior was tested.

### 01_basic_user_input.py

**Status:** PASS

**Description:** Collect typed settings with @pause before filtering a batch of scores.

**Result:** Fast and accurate modes selected different scores. A blank size used all four. Rejected invalid modes, thresholds and batch sizes.

---

### 02_step_user_input.py

**Status:** PASS

**Description:** Collect content preferences on a Step and compare agent and local executors.

**Result:** Verified transmitted preferences, a keyless local brief, invalid settings and blank input before generation.

---

### 03_step_user_input_streaming.py

**Status:** PASS

**Description:** Follow a streaming workflow as it collects preferences for a short explanation.

**Result:** Verified step pause and continuation, transmitted preferences, invalid settings and blank input before generation.

---
