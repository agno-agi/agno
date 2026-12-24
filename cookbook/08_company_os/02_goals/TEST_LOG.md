# 24 December 2026

### manage_goals.py

**Status:** PASS

**Description:** `python cookbook/08_company_os/02_goals/manage_goals.py`. Ran the standalone script with temporary SQLite, including with Python optimization enabled.

**Result:** Alice owned Documentation. Archiving left Support visible and restoration returned both Goals. No model calls.

---

### cascading_archive.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/02_goals/cascading_archive.py` normally and with `-O` in temporary SQLite.

**Result:** The Goal archive left zero visible projects and tasks. Restore brought back the Windows guide and one task. Restoring the earlier draft separately brought the count to two. Sixteen related framework cases passed on sync and async SQLite, and the same cases passed on isolated PostgreSQL 18 with the fixture URL redirected to a temporary container.
