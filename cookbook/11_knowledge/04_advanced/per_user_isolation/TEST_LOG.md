# Per-user retrieval test log

## 28 December 2026 · Named lessons

### All 18 database examples

**Status:** PASS (offline)

**Description:** Compare the two user views and unscoped results. Supply unexpected rows and invalid or missing agent sources.

**Result:** Qdrant, Chroma and LanceDB ran locally with fixed embeddings. Other services used fixtures. The 180 negative cases passed. No external tenant data was accessed.

## 2026-12-24 · Retrieval and source checks

The development and demo interpreters each imported all 18 scripts with credentials removed and network access blocked. Every script ran twice through an offline harness. Chroma ran twice in each environment. The harness used fixed embeddings and scripted model responses, with a real Agno search tool. It checked both users' private notes, the shared entrance, the three-note unscoped search and the sources returned to Alice's agent.

The **simulated** rows used in-memory Chroma in place of the named backend with simulated provider clients. They cover the script's setup, retrieval flow and cleanup. External services, index readiness and real model behavior remain unverified.

| Script | Status | Observation |
| --- | --- | --- |
| [cassandra_db.py](cassandra_db.py) | PASS (simulated) | The setup selected a fresh table, configured the Cassandra session and shut down its cluster. |
| [chroma_db.py](chroma_db.py) | PASS (local index) | A real in-memory Chroma collection in both environments returned two notes per user and three without a user ID. |
| [clickhouse_db.py](clickhouse_db.py) | PASS (simulated) | Both client close calls ran. Separate SDK unit tests checked owner filters on recorded SQL. |
| [couchbase_db.py](couchbase_db.py) | PASS (simulated) | The generated search index and collection were cleaned up separately. |
| [elasticsearch_db.py](elasticsearch_db.py) | PASS (simulated) | Both transport cleanup paths ran for the temporary index. |
| [lance_db.py](lance_db.py) | PASS (local index) | A real temporary LanceDB table returned the two scoped notes per user and all three unscoped. |
| [milvus_db.py](milvus_db.py) | PASS (simulated) | The setup used a unique collection with the standalone server URI. |
| [mongo_db.py](mongo_db.py) | PASS (simulated) | The setup requested a separate collection. Separate SDK tests exercised MongoDB queries against a fake client. |
| [opensearch_db.py](opensearch_db.py) | PASS (simulated) | The run closed both transports and targeted the generated index for cleanup. |
| [pgvector_db.py](pgvector_db.py) | PASS (simulated) | The run used a distinct table name each time and requested table cleanup. |
| [pinecone_db.py](pinecone_db.py) | PASS (simulated) | Cleanup passed only the generated namespace to the deletion method. The serverless index was left alone. |
| [qdrant_db.py](qdrant_db.py) | PASS (local index) | Real in-memory Qdrant returned the expected views after creating its separate async collection. Local payload indexes emitted the expected warning. |
| [redis_db.py](redis_db.py) | PASS (simulated) | The run used a fresh vector index and requested index cleanup. |
| [singlestore_db.py](singlestore_db.py) | PASS (simulated) | The run selected a disposable collection and disposed of its engine. |
| [surreal_db.py](surreal_db.py) | PASS (simulated) | The run signed in with both clients and closed them. Separate SDK tests recorded the owner-scoped queries. |
| [upstash_db.py](upstash_db.py) | PASS (simulated) | The async search fell back to synchronous retrieval with the owner intact. Only the temporary namespace was dropped. |
| [valkey_db.py](valkey_db.py) | PASS (simulated) | The run used a separate index and requested index cleanup. |
| [weaviate_db.py](weaviate_db.py) | PASS (simulated) | The run selected a new collection and closed the client after cleanup. |

Each of the 18 scripts rejected five unexpected result sets and five invalid agent reference lists, including a replacement note that left the result count unchanged. All 180 error cases stopped before displaying the affected results.

### Related tests

The cookbook checks passed 146 cases, including two simulated failures per backend. An additional 95 unit tests passed in development and 135 in the demo environment. Four loader tests initially failed in development because Google Cloud Storage was absent. The loader suite passed in the demo environment with its installed SDK and simulated cloud calls.

```bash
.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py
.venv/bin/python -m pytest -q \
    libs/agno/tests/unit/agent/test_agent_knowledge_user_isolation.py \
    libs/agno/tests/unit/vectordb/test_lancedb_user_isolation.py \
    libs/agno/tests/unit/vectordb/test_chromadb_user_isolation.py
.venvs/demo/bin/python -m pytest -q \
    libs/agno/tests/unit/knowledge/test_loader_content_owner.py \
    libs/agno/tests/unit/vectordb/test_qdrant_user_isolation.py \
    libs/agno/tests/unit/vectordb/test_mongodb_user_isolation.py \
    libs/agno/tests/unit/vectordb/test_surrealdb_user_isolation.py \
    libs/agno/tests/unit/vectordb/test_clickhouse_user_isolation.py
```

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
