# Projects checks

## 28 December 2026

Ran with temporary SQLite and outbound connections blocked.

| Example | Status | Result |
| --- | --- | --- |
| [manage_projects.py](manage_projects.py) | PASS | The installation Project moved from proposed to active to done and kept its completed state through archive and restore. |

## 24 December 2026

### manage_projects.py

**Status:** PASS

**Description:** `python cookbook/08_company_os/02_projects/manage_projects.py`. Ran the standalone script with temporary SQLite, including with Python optimization enabled.

**Result:** The guide moved through proposed, active and done. Archiving left only the walkthrough. The restored guide retained done. No model calls.
