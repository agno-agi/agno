# Test Log - 13_saved_baselines

## 28 December 2026

### [async_save_load.py](async_save_load.py), [reload_baseline.py](reload_baseline.py), [save_baseline.py](save_baseline.py)

**Status:** PASS (offline)

**Description:** Saved and reopened temporary rollout results through the sync and async APIs. Also loaded the offline sample.

**Result:** The sample returned a pass rate of 0.75. Both new saves could be loaded for export.

See [run commands](README.md) and the [offline test setup](../TEST_LOG.md).

---

Tested 2026-07-20 with `OpenAIResponses(id="gpt-5.5", reasoning_effort="low")`.

### save_baseline.py

**Status:** PASS

**Description:** Saved a live twelve-attempt result as a plain JSON baseline.

**Result:** `product-a` passed 3/6 (0.50) and `product-d` passed 3/6 (0.50).
All twelve attempts were written to the generated baseline artifact.

**Calibration:** The first task set (`product-a`, `product-b`, k=4) saturated at
4/4 on both rows. `product-b` was replaced with `product-d` and k was raised to
six before this PASS was recorded.

---

### reload_baseline.py

**Status:** PASS

**Description:** Saved and reloaded a baseline, then compared its complete
`summary()` result with the live object.

**Result:** `product-a` passed 2/4 (0.50) and `product-c` passed 4/4 (1.00).
The aggregate pass rate was 0.75 and both fingerprints survived the round trip.

---

### async_save_load.py

**Status:** PASS

**Description:** Used `arun_rollouts`, `asave`, and `aload` inside one event loop.

**Result:** `product-a` passed 3/4 (0.75) and `product-b` passed 4/4 (1.00).
The async round trip preserved all eight attempts and the complete summary.

---

### _packing.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/13_saved_baselines/_packing.py` twice through the calling scripts in development and demo with simulated model responses for rollouts.

**Result:** The helper produced two scored tasks through the sync and async writers.

---

### save_baseline.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/13_saved_baselines/save_baseline.py` twice through the example entry point in development and demo with simulated model responses for rollouts.

**Result:** Four attempts were saved and reopened. The mixed result exported successfully.

---

### async_save_load.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/13_saved_baselines/async_save_load.py` twice through the example entry point in development and demo with simulated model responses for rollouts.

**Result:** The sample yielded four attempts with a 0.75 pass rate. Reopening both generated files required no provider calls.

---

### reload_baseline.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/22_environments/13_saved_baselines/reload_baseline.py` twice through the example entry point in development and demo with simulated model responses for rollouts.

**Result:** The async writer saved four attempts and the loaded summary matched the original.

---
