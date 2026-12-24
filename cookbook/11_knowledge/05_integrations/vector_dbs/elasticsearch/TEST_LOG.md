# Elasticsearch test log

## 2026-12-24 · Offline integration checks

Each script ran twice with network access blocked in both the development and demo environments. The checks used Agno's real Elasticsearch adapter with simulated Python clients, fixed embeddings and deterministic streaming model responses. No Docker server, Elasticsearch SDK or OpenAI service was used. Live indexing, ranking and model quality remain unverified.

In both environments all three scripts imported without the Elasticsearch package. A simulated existing index stopped each run before indexing or deletion. Empty ingestion prevented the model call. Injected failures during ingestion, response streaming and cleanup still closed the clients.

### 01_vector_search.py

**Status:** PASS (offline)

**Description:** Ran the default recipe and the optional PDF branch, then supplied a missing PDF.

**Result:** A real PDF reader extracted text from a synthetic one-page recipe. Both sources reached the search tool and a streamed response. The missing path stopped execution before a client was created.

### 02_async_search.py

**Status:** PASS (offline)

**Description:** Checked the async bulk insert, name lookup, search, streamed response and cleanup.

**Result:** The tool returned the lime juice passage. Index removal ran before the async and sync clients closed.

### 03_hybrid_search.py

**Status:** PASS (offline)

**Description:** Inspected the search request and the chat history tool's response on the second turn.

**Result:** The request selected a single result and weighted vector and keyword clauses at 0.7 and 0.3. The real in-memory SQLite session provided the first question to the history tool. No session file remained.
