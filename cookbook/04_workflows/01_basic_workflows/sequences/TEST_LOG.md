# Test Log: 04_workflows/01_basic_workflows/sequences

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### workflow_with_file_input.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/01_basic_workflows/sequences/workflow_with_file_input.py` from the repository root.

**Result:** Read the CSV attachment and counted 24 books across three branches without a model.

---

### workflow_with_session_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/01_basic_workflows/sequences/workflow_with_session_metrics.py` from the repository root.

**Result:** Checked the team, writer and session usage with scripted responses. Failure stopped the workflow before the next step.

---

### mixed_execution.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/01_basic_workflows/sequences/mixed_execution.py` from the repository root.

**Result:** The writer received the formatted team review and produced the announcement.

---

### workflow_using_steps_nested.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/01_basic_workflows/sequences/workflow_using_steps_nested.py` from the repository root.

**Result:** Checked how the list of completed steps changed with each release description.

---

## 25 December 2026 · CSV file input

### [workflow_with_file_input.py](./workflow_with_file_input.py)

**Status:** PASS

**Description:** Read the file attachment in the first step and aggregate the parsed rows in the second.

**Result:** In development and demo Python, two isolated runs returned 24 books across three branches. A different fixture returned 15 across two branches with a repeated branch name. Missing, empty, header-only and malformed inputs failed as expected. No provider calls or downloads were made.

---

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [workflow_with_session_metrics.py](workflow_with_session_metrics.py)

**PASS** · The team step recorded 34 tokens, the writer 17 and the session 51. The delegated reviewer used another 17 not included in these step totals. A failed review stopped before writing. A simulated provider rejection surfaced as an error.

---

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [../../00_quickstart/release_notes.py](../../00_quickstart/release_notes.py)

**PASS** · A simulated reviewer and writer produced release notes.

### [../../00_quickstart/filter_changes.py](../../00_quickstart/filter_changes.py)

**PASS** · All four sync, async and streaming combinations returned formatted release notes.

### [mixed_execution.py](mixed_execution.py)

**PASS** · The team delegated, then the writer received the formatted findings.

---

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked. Model calls used scripted responses.

### [../../00_quickstart/release_notes.py](../../00_quickstart/release_notes.py)

**PASS** Both agents ran in sequence with simulated release notes.

### [../../00_quickstart/filter_changes.py](../../00_quickstart/filter_changes.py)

**PASS** All four mode combinations exposed only public changes to the writer. A rejected model request stopped each mode before formatting.

### [../../00_quickstart/release_checklist.py](../../00_quickstart/release_checklist.py)

**PASS** Both modes preserved task order and removed the duplicate.

### [workflow_using_steps_nested.py](workflow_using_steps_nested.py)

**PASS** Streaming showed both optional checks, one check and no checks, with the right final checklist each time.

---

## Earlier checks

### ../../00_quickstart/release_notes.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/04_workflows/00_quickstart/release_notes.py`

**Description:** Ran the two steps on three commit messages and compared their outputs.

**Result:** The reviewer selected CSV export and search for names with accents. The writer described both changes to the reader. Neither step included the test fixture refactor.

---

### ../../00_quickstart/filter_changes.py

**Status:** PENDING

**Description:** Runs ../../00_quickstart/filter_changes.py and validates expected behavior.

---

### ../../00_quickstart/release_checklist.py

**Status:** PENDING

**Description:** Runs ../../00_quickstart/release_checklist.py and validates expected behavior.

---

### workflow_using_steps_nested.py

**Status:** PENDING

**Description:** Runs workflow_using_steps_nested.py and validates expected behavior.

---

### workflow_with_session_metrics.py

**Status:** PENDING

**Description:** Runs workflow_with_session_metrics.py and validates expected behavior.

---

### ../../00_quickstart/release_checklist.py

**Status:** PASS (local, 2026-12-25)

**Description:** Execute the checklist group synchronously and asynchronously.

**Result:** Both modes returned three checkboxes with the repeated task present once. Verified with the development and demo interpreters with external connections blocked.

---
