# multiple_tool_calls test log

## 2026-12-24 · Offline checks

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
