## 2026-12-24 · Offline import and cleanup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. These checks use stand-ins for providers. They verify
script behavior without running a live database, embedding or model request.
Paths below are relative to this folder.

### cassandra_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### chroma_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### clickhouse_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### couchbase_db.py

**Status:** PASS (offline)

**Description:** Verified that import skips credential lookup and each run isolates storage.

**Result:** Two simulated failures used distinct collections. Each search index mapped to the matching collection and both cleanup calls ran. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### elasticsearch_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### lance_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### milvus_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### mongo_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### opensearch_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### pgvector_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### pinecone_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Cleanup passed the generated namespace to delete on two simulated failures and left the index intact. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### qdrant_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### redis_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### singlestore_db.py

**Status:** PASS (offline)

**Description:** Verified that import skips credential lookup and each run isolates storage.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### surreal_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### upstash_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures called drop_namespace with distinct generated names and never reset the index. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### valkey_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

### weaviate_db.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. The separate import with installed packages was skipped because an optional dependency was unavailable.

---
