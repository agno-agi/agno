# Test Log - _16_policy_settings

Tested 2026-07-20 with `gpt-5.5`, comparing low and high reasoning effort.

### basic.py

**Status:** PASS

**Description:** Applied a high-reasoning model override to the same environment
and rendered a policy-only diff.

**Result:** Low: `product-a` 3/4 (0.75), `product-d` 1/4 (0.25). High: both
rows 4/4 (1.00). The diff reported +0.25 and +0.75 with policy changed.

---

### reasoning_effort.py

**Status:** PASS

**Description:** Inspected the fingerprint split and per-task deltas across low
and high reasoning effort.

**Result:** Low: `product-a` 3/4 (0.75), `product-e` 3/4 (0.75). High: both
rows 4/4 (1.00). Environment fingerprints matched, policy fingerprints differed,
and each task improved by +0.25.

---

### _comparison.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/_16_policy_settings/_comparison.py` twice through the calling scripts in development and demo with simulated model responses for rollouts.

**Result:** Both scripts used four low and four high effort requests with the same environment.

---

### basic.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/_16_policy_settings/basic.py` twice through the example entry point in development and demo with simulated model responses for rollouts.

**Result:** The two per-task comparisons printed after eight scripted responses.

---

### reasoning_effort.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/_16_policy_settings/reasoning_effort.py` twice through the example entry point in development and demo with simulated model responses for rollouts.

**Result:** The environment matched across runs while policy fingerprints differed.

---
