# multiple_tool_calls test log

## 28 December 2026

### calculator.py

**Status:** PASS (offline)

**Description:** Replayed the expected calls and a run with an extra addition.

**Result:** The extra call appeared in the recorded sequence. Provider rejection was handled separately.

---

## 2026-12-24 · Results and failure cases

The development and demo environments used temporary directories with network access blocked. Imports ran without credentials. Model responses came from local transport fixtures. All model examples raised a run error on a simulated provider rejection.

### [calculator.py](calculator.py)

**PASS** The two checks agreed on the expected pair. When the second tool was missing or a third tool ran, the strict check failed and the permissive one passed.

---

## 2026-12-24 · Earlier offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [calculator.py](calculator.py)

**PASS** Exact and subset checks both passed on one response containing multiply and exponentiate.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

### calculator.py

**Status:** PASS

**Description:** Two evaluations: exact match for multiply and exponentiate, and subset matching with `allow_additional_tool_calls=True` requiring only multiply. Both passed.

---
