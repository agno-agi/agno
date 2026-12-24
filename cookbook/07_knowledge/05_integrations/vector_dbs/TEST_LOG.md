## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `01_qdrant.py`
- `02_local.py`
- `03_managed.py`
- `04_pgvector.py`
- `05_scylladb.py`

**Description:** Imported each file from a temporary working directory in both development and demo environments with no credentials and network calls blocked.

**Result:** All listed files imported silently without writing files or requiring optional provider packages missing from these environments. The Knowledge regression suite passed 148 tests with provider substitutes. Live services and model outputs remain unverified.

With simulated providers, 01 and 04 both required the Cohere key before indexing. The first lookup skipped reranking and only the hybrid lookup used Cohere.

---

## 2026-12-24 · Offline setup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The suite replaces provider libraries with stand-ins.
It checks that importing the scripts below does no work. No external services
or paid model calls were used. Paths are relative to this folder.

Additional local runs used the actual retrieval adapters with network
access blocked, fixed embedding vectors and intercepted model responses.
The embedded comparison ran with `.venv/bin/python` and the installed
Chroma and LanceDB clients.

### 01_qdrant.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two simulated insert failures used distinct collection names and invoked cleanup. Real import skipped because Cohere is absent.

---

### 02_local.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Ran twice with actual Chroma in memory and temporary LanceDB. Both returned the French press passage in their two results with placeholder embeddings. Ranking quality was outside this check.

---

### 03_managed.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Checked the dimension and serverless specification. Two simulated insert failures cleaned up distinct generated namespaces. Real import skipped because Pinecone is absent.

---

### 04_pgvector.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two simulated insert failures used distinct table names and invoked cleanup. Real import skipped because Cohere is absent.

---

### 05_scylladb.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two simulated failures used distinct table names, invoked cleanup and shut down the cluster. Real import skipped because CassIO is absent.

---
