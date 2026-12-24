## 2026-12-24 · PgVector and external retrievers

All four scripts passed credential-free imports and pattern checks in both
development and demo. The checks used simulated OpenAI HTTP responses and
disabled outbound access. No live model, embedding quality, remote data or
hosted database was tested.

### 08_pgvector_search.py

**Status:** PASS (isolated PostgreSQL 18)

**Description:** Ran 24 combinations per interpreter covering both API modes,
vector and weighted hybrid queries, sample notes and a generated text PDF,
with no removal, name removal or metadata removal.

**Result:** Verified the returned passage, metadata, query, SQL ranking
expressions and row counts. Name removal left one row and metadata removal
left none. Six failure checks covered missing input, an existing table,
missing indexed content, refused removal, a skipped search and a model error.
The existing table and its row survived all cases. Each new index was removed.

### 09_pgvector_history.py

**Status:** PASS (isolated PostgreSQL 18)

**Description:** Checked two calls in a single session, a skipped recipe search,
a model error and a skipped history lookup.

**Result:** The first call searched the recipe and the second retrieved the
original question. PostgreSQL retained both matching run IDs in one session
after the vector table was removed. Failure cases stopped without printing
a history answer. Each interpreter used a separate disposable cluster.

### 10_langchain_retriever.py

**Status:** PASS (local Chroma, cached optional packages)

**Description:** Ran sync and async agent calls with an explicit retriever
and a vector store. Also simulated a skipped search and a model error.

**Result:** LangChain indexed five passages and retrieved one with both
broadcast dates and the source filename. Both agent modes used synchronous
retrieval. All temporary collections were removed. The replay loaded
LangChain Chroma and text splitters from the local wheel cache.

### 11_llamaindex_retriever.py

**Status:** PASS (in memory, cached optional packages)

**Description:** Ran sync and async agent calls with the included text and
a short local essay fixture. Checked a missing file, skipped search and model
error. The replay loaded LlamaIndex and missing dependencies from cached wheels.

**Result:** Each successful call supplied one matching passage with the
source filename. Both agent modes used synchronous retrieval. The missing
file stopped the example before embedding. Neither failure printed an answer.

---

## 2026-12-24 · Local recipe indexes

Both scripts passed credential-free import checks in development and demo.
With network calls blocked, development tested Chroma and LanceDB and demo
tested Chroma and Qdrant. Each interpreter also ran all three adapters by
adding the other environment's installed packages as a fallback. The checks
used real local indexes, simulated OpenAI HTTP responses and a substitute
sparse encoder. No live model, sparse download or hosted service was tested.

### 06_local_agent.py

**Status:** PASS (offline)

**Description:** Ran all combinations of synchronous or asynchronous calls,
vector or hybrid search and sample notes or a generated local PDF against
each adapter. Checked the query, source, retrieved text, metadata and answer.

**Result:** Each successful run returned the curry passage. Verified the
Chroma word filter, LanceDB full-text index and Qdrant sparse search.
An initial async Qdrant run had no collection. Explicitly creating it on
the separate in-memory async client fixed the issue. Missing input, skipped
search and simulated model errors stopped the example.

### 07_remove_vectors.py

**Status:** PASS (offline)

**Description:** Checked both removal methods per store and a simulated
refusal to remove vectors.

**Result:** Name removal left two searchable recipes and metadata removal
left only Published curry. The SQLite catalog retained three entries in
both cases. A refusal raised an error. Temporary folders were removed.

---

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
