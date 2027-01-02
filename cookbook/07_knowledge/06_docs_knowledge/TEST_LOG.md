# DocsKnowledge cookbook checks

### 03_agent_os.py

**Status:** PASS

**Description:** Started `cookbook/07_knowledge/06_docs_knowledge/03_agent_os.py`
with TestClient and disposable PostgreSQL with pgvector, without running the
indexing script.

**Result:** The shared collection was ready before the first request, listed
zero pages and made no fetch or embedding calls. `/health` returned 200.

---

## Indexed site checks

Ran the scripts in this directory against disposable PostgreSQL with pgvector.
The harness supplied deterministic OpenAI embedding responses and a one-page
site. It exercised the chat examples' search and filesystem tools in place of
live model calls. AgentOS checks used both TestClient and a local Uvicorn server.
The local example fetched over HTTP. These checks measure functionality only.

### 01_index.py

**Status:** PASS

**Description:** Build an index.

**Result:** A one-page fixture published on a fresh pgvector database.

---

### 02_agent.py

**Status:** PASS

**Description:** Search with an Agent.

**Result:** The configured knowledge returned the expected page through search.

---

### 03_agent_os.py

**Status:** PASS

**Description:** Serve with AgentOS.

**Result:** TestClient and Uvicorn both listed the published page and source.
Uvicorn imported `03_agent_os:app` and served the first catalog request without
an explicit setup call.

---

### 04_refresh.py

**Status:** PASS

**Description:** Refresh with progress.

**Result:** The observer reported one page checked and zero updated.

---

### 05_embedding.py

**Status:** PASS

**Description:** Select an embedder.

**Result:** The separate collection indexed at 1,024 dimensions.

---

### 06_pgvector.py

**Status:** PASS

**Description:** Configure PgVector.

**Result:** The specified table and HNSW settings supported publication.

---

### 07_full_page.py

**Status:** PASS

**Description:** Read a pinned page.

**Result:** The top hit expanded to its full Markdown at the returned revision.

---

### 08_filesystem.py

**Status:** PASS

**Description:** Browse with tools.

**Result:** The tree listed agent.md and the tool read its body.

---

### 09_local.py

**Status:** PASS

**Description:** Run `09_local.py` with a localhost URL, disposable PostgreSQL and deterministic embeddings.

**Result:** The example fetched the index and its Markdown page using only the configured local URL. Search returned the configured citation URL and the full page was readable.

---

### README.md / Adopt an existing index

**Status:** PASS

**Description:** Run the adoption example against a site indexed by `Knowledge.sync_pages()`.

**Result:** The first refresh returned `unchanged`, preserved the page revision and made no embedding calls.

---

### 10_page_context.py

**Status:** PASS

**Description:** Ran the standalone search and both conversation turns against disposable PostgreSQL with a local site fixture, deterministic embeddings and a recording model.

**Result:** The compact JSON included a citation URL and revision. Both requests received complete pages. The follow-up searched the current question, the previous one and both together.

---

### 11_shared_tools.py (direct invocation and evaluation)

**Status:** PASS

**Description:** Ran `cookbook/07_knowledge/06_docs_knowledge/11_shared_tools.py` with `--refresh` and `--check` on disposable pgvector with a one-page fixture and deterministic embeddings.

**Result:** Direct search and `cat` returned the published page. SearchEval verified the corpus and ranked the page first with zero errors. Each of the direct search and evaluation used one query embedding.

---

### 11_shared_tools.py

**Status:** PASS

**Description:** Ran both branches of `cookbook/07_knowledge/06_docs_knowledge/11_shared_tools.py` against disposable PostgreSQL with a fixture site, deterministic embeddings and the HTTP server start mocked.

**Result:** The refresh published one page. A fresh instance prefetched its full text. An in-process MCP client discovered both tools, matched structured search results to JSON text and read the page with `cat`.

---

### 10_page_context.py (inherited search result format)

**Status:** PASS

**Description:** Ran `cookbook/07_knowledge/06_docs_knowledge/10_page_context.py` on disposable pgvector with a fixture site, deterministic embeddings and a recording model.

**Result:** The direct tool returned scored sections. Context inherited the configured format and supplied the full page on both turns. The follow-up used the current, previous and combined questions.

---

### 11_shared_tools.py (inherited search result format)

**Status:** PASS

**Description:** Ran `cookbook/07_knowledge/06_docs_knowledge/11_shared_tools.py` with `--refresh` and `--check` against the fixture site and called both tools through an in-process MCP client.

**Result:** Context inherited the configured format. MCP returned matching JSON and structured results with `confidence`. The filesystem read succeeded and the evaluation ranked the expected page first.

---

### 11_shared_tools.py (registered search evaluation)

**Status:** PASS

**Description:** Ran `cookbook/07_knowledge/06_docs_knowledge/11_shared_tools.py` with `--refresh` and `--check "How do I create an agent?" /first-agent` using disposable pgvector, a one-page local site and a stub embedding endpoint.

**Result:** Published one page, printed the direct search and page body, then observed a second query embedding for evaluation. The report included a corpus revision, rank 1, HitRate@5 and MRR@10 of 1.0, and zero errors.

---

### 11_shared_tools.py (worker and adapter regression)

**Status:** PASS

**Description:** Repeated `cookbook/07_knowledge/06_docs_knowledge/11_shared_tools.py --refresh` and `--check` with disposable PostgreSQL, a local page and stub embeddings after changing worker admission and tool dispatch.

**Result:** The registered search returned `/first-agent` at rank 1 with a corpus revision and zero errors.

---

### 11_shared_tools.py (evaluation-only scheduling)

**Status:** PASS

**Description:** Ran `cookbook/07_knowledge/06_docs_knowledge/11_shared_tools.py` with `--refresh` and `--check` after removing the vector database scheduling callback. Used a local site, deterministic embeddings and disposable pgvector.

**Result:** The published page was retrieved at rank 1 with zero evaluation errors.

---

### 10_page_context.py

**Status:** PASS

**Description:** Ran the example's Agent with a recording model against a restored PostgreSQL documentation index and saved query embeddings. Checked sync and async turns, then invoked the search and read tools.

**Result:** One excerpt message preceded the question in both runs. The wrapped message contained 16,000 characters within the 16,000-character budget. The read returned the revision from search. No live answer generation was used.

---

### 04_refresh.py --dry-run

**Status:** PASS

**Description:** Ran `cookbook/07_knowledge/06_docs_knowledge/04_refresh.py --dry-run`
with an empty PostgreSQL catalog and a local site listing 4,122 pages.

**Result:** Preview reported 4,122 new paths. The site received one request for
`llms.txt` and no requests for page bodies. No model credentials were supplied.

---
