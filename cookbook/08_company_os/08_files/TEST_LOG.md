# Files checks

## 28 December 2026

Ran with temporary SQLite and outbound connections blocked.

| Example | Status | Result |
| --- | --- | --- |
| [company_file_tree.py](company_file_tree.py) | PASS | Found the goal and task files, then attached wiki/rules.md. |
| [manage_playbook.py](manage_playbook.py) | PASS | The second version requested a Windows review and recorded why the team should wait. |
| [resolve_edit_conflict.py](resolve_edit_conflict.py) | PASS | Version three retained the Linux, Windows and macOS checks. |

## 24 December 2026

### manage_playbook.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/08_files/manage_playbook.py` normally and with `-O` against temporary SQLite without a model key.

**Result:** The draft at version 1 became a request for review at version 2. The decision and the reason for waiting appeared in both runs.

---

### resolve_edit_conflict.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/08_files/resolve_edit_conflict.py` normally and with `-O` using aiosqlite without a model key.

**Result:** The stale write was refused in each run. Reading the current version preserved the Windows result. Version 3 contained all three platform checks.

### company_file_tree.py

**Status** PASS offline on 24 December 2026

**Description** Ran with and without Python optimization using temporary
SQLite. Searched the shared tree, then attached the rules page.

**Result** Search returned a Goal page and a task file. Only the wiki
page was attached. All 311 file, rules, route and task context checks
passed, including confirmation and the actual input at run time. Two
FastAPI warnings concerned the existing duplicate get_config operation ID.
