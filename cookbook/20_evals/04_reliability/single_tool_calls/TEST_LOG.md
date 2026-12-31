# single_tool_calls test log

## 28 December 2026

### calculator.py

**Status:** PASS (offline)

**Description:** Replayed a calculator call and a response that skipped the tool.

**Result:** The check distinguished the two runs and surfaced provider rejection.

---

## 2026-12-24 · Results and failure cases

The development and demo environments used temporary directories with network access blocked. Imports ran without credentials. Model responses came from local transport fixtures. All model examples raised a run error on a simulated provider rejection.

### [calculator.py](calculator.py)

**PASS** One factorial tool call satisfied the name and argument checks. A wrong argument and a missing execution produced distinct failures.

---

## 2026-12-24 · Earlier offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [calculator.py](calculator.py)

**PASS** Factorial and the multiplication argument check passed.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

### calculator.py

**Status:** PASS

**Description:** Two evaluations: factorial tool call check and multiply with argument validation (`expected_tool_call_arguments`). Both passed.

---

### calculator.py

**Status:** PASS (local, 2026-12-25)

**Description:** Check the expected factorial tool call against scripted model responses.

**Result:** Correct and incorrect arguments, a missing call and provider rejection followed separate paths. Verified with the development and demo interpreters with external connections blocked.

---
