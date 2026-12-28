# Workflow Quickstart checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### release_checklist.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/00_quickstart/release_checklist.py` from the repository root.

**Result:** The group removed the repeated review task and printed three checkboxes. Both sync and async runs worked without a model.

---

### release_notes.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/00_quickstart/release_notes.py` from the repository root.

**Result:** Two simulated model requests ran in order. The writer received the reviewer’s selection.

---

### filter_changes.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/00_quickstart/filter_changes.py` from the repository root.

**Result:** The Python filter selected the public entries. Verified sync, async and both event streams, including provider rejection.

---
