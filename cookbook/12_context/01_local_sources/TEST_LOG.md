# Read a project or update a local database

## 28 December 2026

### [project_workspace.py](project_workspace.py), [database_read_write.py](database_read_write.py), [restricted_writes.py](restricted_writes.py)

**Status:** PASS (offline)

**Description:** Exercise the repository reader and two SQLite examples.

**Result:** The workspace reader opened the provider and toolkit sources. The contacts example read back Ada and Grace. SQLite rejected writes through the reader. The audit log writer received only record_event and the new row was read back.
