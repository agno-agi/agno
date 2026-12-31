## 2026-12-24 · Offline import and cleanup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. These checks use stand-ins for providers. They verify
script behavior without running a live database, embedding or model request.
Paths below are relative to this folder.

### chroma_db_batch_size_limit.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** The simulated run used in-memory storage without dropping collections or removing directories. A separate network-blocked import with installed packages also passed.

---

### couchbase_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used distinct collections. Each search index mapped to the matching collection and both cleanup calls ran. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### qdrant_db_offline_mode.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** The simulated run used in-memory storage without dropping collections or removing directories. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### weaviate_db_upsert.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---
