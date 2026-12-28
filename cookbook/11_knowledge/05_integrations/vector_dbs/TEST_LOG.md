# Vector database checks

## 28 December 2026 · Named lessons

### local_agent.py, remove_vectors.py

**Status:** PASS (offline)

**Description:** Run sync and async searches, missing-source cases and scoped removals with the local Chroma, LanceDB and Qdrant adapters.

**Result:** All 40 scenarios passed with simulated embeddings and model output. All 39 temporary directories were removed. The missing PDF input was rejected before setup.

## 25 December 2026 · Search a Cosmos DB MongoDB vCore index

### cosmos_mongodb_search.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/05_integrations/vector_dbs/cosmos_mongodb_search.py` — Read three nearby recipes from an existing vector index and pass their names and contents to the agent.

**Result:** Both interpreters ran against a simulated PyMongo client and embedding with a streamed model fixture. Verified the search pipeline, field projection, TLS settings, timeout and connection cleanup. A missing host, a URI supplied in place of the host, an incorrect vector length, an empty collection and a database failure all stopped before the answer. Live Cosmos DB, index compatibility and model quality remain unverified.

---

## 2026-12-25 · Cassandra and Couchbase

Both Python 3.12 environments passed two scoped import checks, two
pattern checks, 174 script scenarios and 139 framework adapter tests
each. SDKs were loaded from cached wheels. Database operations and
OpenAI and Mistral HTTP responses were simulated. No network, Docker
server, remote document or paid model was used.

### cassandra_search.py

**Status:** PASS (92 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py --async --mistral --agent-guide agents.md`

**Description:** Exercised sync and async OpenAI and Mistral ingestion,
a local Markdown guide, generated PDF and built-in text. Captured CassIO
schema, insert and nearest-neighbor statements and deletion requests
by name and metadata.

**Result:** The fixture saw a new keyspace before the table, vector and
metadata indexes, 1,024-dimensional embeddings, retrieved text, filtered
deletion and scoped cleanup. Covered name collisions, invalid inputs,
setup and model failures, empty and skipped searches, refused deletion,
cleanup failure and connection closure. Live CQL execution and removal
remain unverified.

---

### couchbase_search.py

**Status:** PASS (82 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/couchbase_search.py --async --large`

**Description:** Exercised sync and async ingestion, local and Capella
settings, both embedding sizes, generated PDF and sample text. Inspected
the serialized scope-specific index, vector query, key-value retrieval,
SQL++ deletion parameters and async client shutdown.

**Result:** The fixture saw a missing index followed by zero and then
positive indexed counts. A separate timeout stopped before generation.
Checked 1,536 and 3,072 dimensions, name collisions, invalid inputs,
missing credentials, rejected connection strings, skipped and empty
searches, setup and model errors, removal and cleanup failures. Cleanup
targeted only the new scope and its index. Live cluster setup, indexing
and removal remain unverified.

---

## 2026-12-25 · Weaviate, SingleStore and Pinecone

Both Python 3.12 environments passed three import checks, three pattern
checks, 161 script scenarios and 147 adapter unit tests each. The Pinecone
unit suite emitted a warning about an unawaited batch coroutine in its
mocked async upsert. The script scenarios exercised real async upsert.
Provider SDKs came from the local wheel cache. All OpenAI and database
responses were simulated. No network, Docker, live database or model was used.

### weaviate_search.py

**Status:** PASS (63 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/weaviate_search.py --async --hybrid-alpha 0.6`

**Description:** Exercised sync and async vector and hybrid retrieval on a
built-in note and generated PDF, local and cloud settings, questions and
name and metadata deletion requests.

**Result:** Checked typed schema and filters, hybrid query text and weight,
vector dimensions, returned context and collection cleanup. Invalid options,
collisions, refused deletion, model errors, skipped tools and empty results
were handled. Server-side metadata matching and deletion remain unverified.

---

### singlestore_search.py

**Status:** PASS (25 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/singlestore_search.py --remove`

**Description:** Checked the SQLAlchemy MySQL dialect against a simulated
PyMySQL connection, with local and cloud settings, CA configuration,
special characters in the password, sample and PDF input, sync and async
ingestion, search and deletion by name.

**Result:** Observed vector DDL, hash index, bound insert and dot product
query, row checks and scoped cleanup. Checked missing input, collisions,
model errors, empty and skipped searches and refused deletion. No SQL
server, certificate handshake or live deletion was tested.

---

### pinecone_search.py

**Status:** PASS (73 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pinecone_search.py --hybrid`

**Description:** Tested sync and async upserts, dense and hybrid search,
PDF and sample input, index checks, polling and both deletion filters.
The real BM25 encoder used a local corpus and a simple test tokenizer.

**Result:** Checked SDK request models, sparse weights, query context,
namespace isolation and cleanup. Covered incompatible, missing and unready
indexes, a name collision, visibility timeout, skipped and empty searches,
model errors and refused deletion. Live consistency, deletion and the
default encoder downloads were not tested.

---

## 2026-12-25 · ClickHouse and MongoDB Atlas search

Both Python 3.12 environments passed the two scoped import and pattern
checks and 110 focused adapter tests with offline fixtures. Development used
cached driver wheels. Server calls and OpenAI responses were simulated.
No external database, model, Docker image or remote file was used.

### clickhouse_search.py

**Status:** PASS (47 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py --history`

**Description:** Checked sync and async ingestion, L2 query parameters,
recipe and guide text, a generated PDF, optional session recall and
deletion requests by name and metadata.

**Result:** ClickHouse Connect bound the table and query parameters.
The fixture saw recipe and guide rows, 1,536-dimensional vectors and
filtered delete requests. SQLite stored the question before the agent
read its history. Skipped tools, empty results, invalid inputs, setup and
model errors, name collisions and refused deletion were exercised. The
table cleanup request was scoped and the temporary SQLite file disappeared.
Live SQL execution and removal remain unverified.

### mongodb_search.py

**Status:** PASS (32 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/mongodb_search.py --hybrid`

**Description:** Checked sync and async vector search, synchronous hybrid
search, index readiness, a custom question, a generated recipe PDF and
scoped cleanup.

**Result:** The PyMongo models and BSON payloads contained a vector index
and, in hybrid mode, a separate keyword index on content. Simulated searches
waited for a usable index and a matching document. The hybrid pipeline
combined both rankings. Missing input, incompatible options, name collisions,
failed setup, missing writes, timeout, skipped retrieval, empty results and
failed generation stopped the example. Actual Atlas indexing, ranking and
collection removal remain unverified.

---

## 2026-12-25 · Three local search services

Both Python 3.12 environments passed scoped import and pattern checks.
The commands below use the development environment. Repeated with
`.venvs/demo/bin/python`. Optional SDKs came from cached wheels. Search
servers, Wikipedia and OpenAI used offline fixtures. No live service,
credential, remote upload, model response or Docker image was tested.

### redis_search.py

**Status:** PASS (22 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/redis_search.py --hybrid`

**Description:** Exercised vector and hybrid queries, sync and async ingestion,
a local PDF, name deletion, index collisions and missing input.

**Result:** RedisVL wrote 1,536-dimensional embeddings to in-memory
fakeredis. The simulated search returned the recipe. Name removal targeted
prefixed keys. A control key survived. Missing results, skipped searches and
model errors withheld the answer and the script requested scoped cleanup.
The server's search and index lifecycle remain unverified.

### valkey_search.py

**Status:** PASS (14 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/valkey_search.py --async`

**Description:** Checked both agent modes with a sample note and a generated
text PDF. Exercised a name collision, missing PDF, missing results, skipped
search and model failure.

**Result:** GLIDE built the index and nearest-neighbor query commands.
The fixture returned the recipe and observed cleanup limited to the
generated index and key prefix. Live indexing and removal remain unverified.

### lightrag_search.py

**Status:** PASS (24 offline scenarios per environment)

**Command:** `.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/lightrag_search.py --async`

**Description:** Checked sync and async queries, optional API-key headers,
PDF and Wikipedia uploads, missing input, pending indexing, server errors,
skipped retrieval and failed generation.

**Result:** The hybrid query requested references and printed a returned file
name. Each upload received a document ID or stopped without an agent call.
The fixture saw no deletion requests. A separate catalog experiment with
`Knowledge.insert` and `ainsert` failed after upload because LightRAG does
not support `update_metadata`. This lesson uses the adapter upload methods
to read the document ID. Actual indexing and source quality remain unverified.

---

## 2026-12-24 · Embedded stores and serverless search

Both Python 3.12 environments passed the scoped imports and pattern checks.
OpenAI requests used synthetic HTTP responses. Optional SDKs missing from
the environments were loaded from cached wheels. No live model, remote
service or external PDF was used.

### surrealdb_search.py

**Status:** PASS (embedded SurrealDB 2.0.0)

**Description:** Checked sync and async calls with a sample note and a
generated text PDF. Also checked invalid input, a skipped search and a
failed model response.

**Result:** Both clients retrieved the curry passage and cuisine metadata.
The initial upsert probe failed on record conversion. Inserting into a fresh
index with `upsert=False` worked. The async client needed its own schema.
All three failure paths stopped without printing an answer.

### milvus_search.py

**Status:** PASS (PyMilvus 2.6.9, Milvus Lite 2.5.1)

**Description:** Ran dense and hybrid retrieval, sync and async, with a local
note or generated PDF. Checked removal by name and five failures covering
missing input, skipped search, model error, refusal to remove and empty text.

**Result:** The real local engine returned the text and Thai metadata on all
eight successful paths. Name removal cleared the recipe. The async SDK
requires awaiting `close()`. Temporary files and local servers were released.
Separate probes found empty text with Lite 3.0 and inconsistent metadata
deletion with 2.5.1. This example checks removal by name only.

### upstash_search.py

**Status:** PASS (simulated Upstash HTTP transport)

**Description:** Checked the installed or cached Upstash SDK with hosted and
OpenAI embeddings, both agent modes, input from notes or PDF, and both
filtered deletion requests. Ten failure cases covered missing settings,
missing PDF, namespace collision, dimension mismatch, pending indexing,
model failure, skipped search and rejected removal.

**Result:** The SDK sent text or vectors as selected. The agent received the
retrieved recipe. The worker verified the requested filter and cleanup
namespace. A collision stopped before writing. Real Upstash indexing,
persistence and deletion remain unverified.

---

## 2026-12-24 · PgVector and external retrievers

All four scripts passed credential-free imports and pattern checks in both
development and demo. The checks used simulated OpenAI HTTP responses and
disabled outbound access. No live model, embedding quality, remote data or
hosted database was tested.

### pgvector_search.py

**Status:** PASS (isolated PostgreSQL 18)

**Description:** Ran 24 combinations per interpreter covering both API modes,
vector and weighted hybrid queries, sample notes and a generated text PDF,
with no removal, name removal or metadata removal.

**Result:** Verified the returned passage, metadata, query, SQL ranking
expressions and row counts. Name removal left one row and metadata removal
left none. Six failure checks covered missing input, an existing table,
missing indexed content, refused removal, a skipped search and a model error.
The existing table and its row survived all cases. Each new index was removed.

### pgvector_history.py

**Status:** PASS (isolated PostgreSQL 18)

**Description:** Checked two calls in a single session, a skipped recipe search,
a model error and a skipped history lookup.

**Result:** The first call searched the recipe and the second retrieved the
original question. PostgreSQL retained both matching run IDs in one session
after the vector table was removed. Failure cases stopped without printing
a history answer. Each interpreter used a separate disposable cluster.

### langchain_retriever.py

**Status:** PASS (local Chroma, cached optional packages)

**Description:** Ran sync and async agent calls with an explicit retriever
and a vector store. Also simulated a skipped search and a model error.

**Result:** LangChain indexed five passages and retrieved one with both
broadcast dates and the source filename. Both agent modes used synchronous
retrieval. All temporary collections were removed. The replay loaded
LangChain Chroma and text splitters from the local wheel cache.

### llamaindex_retriever.py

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

### local_agent.py

**Status:** PASS (offline)

**Description:** Ran all combinations of synchronous or asynchronous calls,
vector or hybrid search and sample notes or a generated local PDF against
each adapter. Checked the query, source, retrieved text, metadata and answer.

**Result:** Each successful run returned the curry passage. Verified the
Chroma word filter, LanceDB full-text index and Qdrant sparse search.
An initial async Qdrant run had no collection. Explicitly creating it on
the separate in-memory async client fixed the issue. Missing input, skipped
search and simulated model errors stopped the example.

### remove_vectors.py

**Status:** PASS (offline)

**Description:** Checked both removal methods per store and a simulated
refusal to remove vectors.

**Result:** Name removal left two searchable recipes and metadata removal
left only Published curry. The SQLite catalog retained three entries in
both cases. A refusal raised an error. Temporary folders were removed.

---

## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `qdrant_comparison.py`
- `local_stores.py`
- `managed_stores.py`
- `pgvector_comparison.py`
- `scylladb_search.py`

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

### qdrant_comparison.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two simulated insert failures used distinct collection names and invoked cleanup. Real import skipped because Cohere is absent.

---

### local_stores.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Ran twice with actual Chroma in memory and temporary LanceDB. Both returned the French press passage in their two results with placeholder embeddings. Ranking quality was outside this check.

---

### managed_stores.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Checked the dimension and serverless specification. Two simulated insert failures cleaned up distinct generated namespaces. Real import skipped because Pinecone is absent.

---

### pgvector_comparison.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two simulated insert failures used distinct table names and invoked cleanup. Real import skipped because Cohere is absent.

---

### scylladb_search.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Two simulated failures used distinct table names, invoked cleanup and shut down the cluster. Real import skipped because CassIO is absent.

---
