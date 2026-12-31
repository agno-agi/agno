# Storage reference checks

## 28 December 2026 · Session migration

**PASS** [migrations.py](migrations.py) passed in both Python environments. The regression test checks the two run IDs in order before and after restoring separate rows and verifies that no database file remains.

## 25 December 2026

### [migrations.py](migrations.py)

**Status:** PASS

**Description:** Run the in-memory migration example twice with each of the development and demo interpreters. Exercise two more down and up cycles on the same database and repeat the upgrade at its target.

**Result:** Both schema versions preserved the two run IDs, order and content. The separate runs table disappeared at 2.5.6 and returned at 3.0.0 without duplicates. An unrecognized table type left the version unchanged. Tests used only synthetic records. A second check compared the legacy session JSON and both separate rows after two consecutive upgrades. Each run kept its ID, session, order and draft text. No database files, credentials or services were needed.

### media_reference.py

**Status:** PASS (local, 2026-12-25)

**Description:** Round-trip a local note and its reference twice.

**Result:** The serialized reference preserved the metadata. The restored storage key retrieved the original text, and each temporary directory closed cleanly. Verified with the development and demo interpreters with external connections blocked.

---

### recency.py

**Status:** PASS (local, 2026-12-25)

**Description:** Rerank two dated library notices.

**Result:** The newer seven o'clock announcement ranked first while the input still listed the older notice first. Verified with the development and demo interpreters with external connections blocked.

---

### hyde.py

**Status:** PASS (local, 2026-12-25)

**Description:** Transform a search query and force a model error.

**Result:** The simulated success combined the original question with the passage. An HTTP error left the original question intact. Verified with the development and demo interpreters with external connections blocked.

---
