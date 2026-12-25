# Storage reference checks

## 25 December 2026

### [migrations.py](migrations.py)

**Status:** PASS

**Description:** Run the in-memory migration example twice with each of the development and demo interpreters. Exercise two more down and up cycles on the same database and repeat the upgrade at its target.

**Result:** Both schema versions preserved the two run IDs, order and content. The separate runs table disappeared at 2.5.6 and returned at 3.0.0 without duplicates. An unrecognized table type left the version unchanged. Tests used only synthetic records. A second check compared the legacy session JSON and both separate rows after two consecutive upgrades. Each run kept its ID, session, order and draft text. No database files, credentials or services were needed.
