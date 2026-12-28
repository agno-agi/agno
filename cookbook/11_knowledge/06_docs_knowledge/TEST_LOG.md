# DocsKnowledge cookbook checks

## 28 December 2026 · Named lessons

### All 11 entry points

**Status:** PASS (offline)

**Description:** Use synthetic refresh reports, page hits, filesystem output and model responses. Block PostgreSQL connections. Inspect both AgentOS apps in process.

**Result:** Both configuration requests returned HTTP 200. Tested revision changes, fallback excerpts, progress callbacks, context across two turns with SQLite, shared MCP tools, custom dimensions and vector tables, and local browser URLs. No site was indexed or served publicly.

## 2026-12-24 · Published Pages guide companions

These checks used both development and demo Python. The page results, refresh reports and model responses were synthetic. Network calls and PostgreSQL connections were blocked. No site was crawled and no provider was called. Live search ranking, page publication and PostgreSQL persistence remain unverified.

### index_pages.py

**Status:** PASS (offline)

**Description:** Constructed the collection and intercepted its refresh.

**Result:** The script printed the simulated completion report.

---

### refresh_pages.py

**Status:** PASS (offline)

**Description:** Invoked the progress callback during an asynchronous refresh.

**Result:** The script used the same collection as 01 and reported one page checked and one updated.

---

### read_full_page.py

**Status:** PASS (offline)

**Description:** Returned one search hit and checked its revision and the 24,000-character expansion limit.

**Result:** The script printed a matching page, fell back to the excerpt when the page exceeded the limit and requested a fresh search when the revision changed.

---

### page_context.py

**Status:** PASS (offline)

**Description:** Used real search formatting and page context with in-memory SQLite for the two agent turns.

**Result:** The tool rounded the score to three decimal places. Both prompts contained the expanded page and the second search included the first question as an alternative.

---

### shared_tools.py

**Status:** PASS (offline)

**Description:** Checked the separate manual refresh, the search and browse tools, a one-case SearchEval and the AgentOS app without server startup.

**Result:** The expected fixture path ranked first. The agent and MCP configuration shared the same tools. An in-process request to `/config` returned HTTP 200 with Manual Assistant. No MCP client connection was tested.

---

## 2026-12-24 · Offline checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py` from the repository root to check safe imports. Paths below are relative to this folder.

These checks ran without PostgreSQL, live pages or paid model calls. Database connections were blocked. Refresh, search and model calls were intercepted. The two app factories were also exercised through local TestClient requests without server startup.

### index_pages.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The configured collection reached the intercepted refresh.

---

### docs_agent.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Agent construction reached the intercepted question.

---

### docs_agent_os.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The app factory returned HTTP 200 at /config and listed Docs Agent without refreshing.

---

### refresh_pages.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The progress callback was passed to an intercepted async refresh.

---

### custom_embeddings.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The custom collection reached the intercepted refresh.

---

### custom_pgvector.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The PgVector configuration reached the intercepted refresh.

---

### read_full_page.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** An empty search produced a visible message.

---

### page_filesystem.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** Intercepted filesystem browsing and the agent request ran in order.

---

### local_pages.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The local site configuration reached the intercepted refresh.

---

### page_context.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The example built the context provider and reached both intercepted turns.

---

### shared_tools.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the example’s execution path.

**Result:** The app factory returned HTTP 200 at /config and listed Manual Assistant. Tests checked the shared tool list and rejected simultaneous refresh and check modes. MCP traffic and live search evaluation remain unverified.

---

## Earlier checks before the app factory changes

Ran the scripts in this directory against disposable PostgreSQL with pgvector.
The harness supplied deterministic OpenAI embedding responses and a one-page
site. It exercised the chat examples' search and filesystem tools in place of
live model calls. AgentOS checks used both TestClient and a local Uvicorn server.
The local example fetched over HTTP. These checks measure functionality only.

### index_pages.py

**Status:** PASS

**Description:** Build an index.

**Result:** A one-page fixture published on a fresh pgvector database.

---

### docs_agent.py

**Status:** PASS

**Description:** Search with an Agent.

**Result:** The configured knowledge returned the expected page through search.

---

### docs_agent_os.py

**Status:** PASS

**Description:** Serve with AgentOS.

**Result:** TestClient and Uvicorn both listed the published page and source.
Uvicorn imported `docs_agent_os:app` and served the first catalog request without
an explicit setup call.

---

### refresh_pages.py

**Status:** PASS

**Description:** Refresh with progress.

**Result:** The observer reported one page checked and zero updated.

---

### custom_embeddings.py

**Status:** PASS

**Description:** Select an embedder.

**Result:** The separate collection indexed at 1,024 dimensions.

---

### custom_pgvector.py

**Status:** PASS

**Description:** Configure PgVector.

**Result:** The specified table and HNSW settings supported publication.

---

### read_full_page.py

**Status:** PASS

**Description:** Read a pinned page.

**Result:** The top hit expanded to its full Markdown at the returned revision.

---

### page_filesystem.py

**Status:** PASS

**Description:** Browse with tools.

**Result:** The tree listed agent.md and the tool read its body.

---

### local_pages.py

**Status:** PASS

**Description:** Run `local_pages.py` with a localhost URL, disposable PostgreSQL and deterministic embeddings.

**Result:** The example fetched the index and its Markdown page using only the configured local URL. Search returned the configured citation URL and the full page was readable.

---

### README.md / Adopt an existing index

**Status:** PASS

**Description:** Run the adoption example against a site indexed by `Knowledge.sync_pages()`.

**Result:** The first refresh returned `unchanged`, preserved the page revision and made no embedding calls.

---

### page_context.py

**Status:** PASS

**Description:** Ran the standalone search and both conversation turns against disposable PostgreSQL with a local site fixture, deterministic embeddings and a recording model.

**Result:** The compact JSON included a citation URL and revision. Both requests received complete pages. The follow-up searched the current question, the previous one and both together.

---

### shared_tools.py (direct invocation and evaluation)

**Status:** PASS

**Description:** Ran `cookbook/11_knowledge/06_docs_knowledge/shared_tools.py` with `--refresh` and `--check` on disposable pgvector with a one-page fixture and deterministic embeddings.

**Result:** Direct search and `cat` returned the published page. SearchEval verified the corpus and ranked the page first with zero errors. Each of the direct search and evaluation used one query embedding.

---

### shared_tools.py

**Status:** PASS

**Description:** Ran both branches of `cookbook/11_knowledge/06_docs_knowledge/shared_tools.py` against disposable PostgreSQL with a fixture site, deterministic embeddings and the HTTP server start mocked.

**Result:** The refresh published one page. A fresh instance prefetched its full text. An in-process MCP client discovered both tools, matched structured search results to JSON text and read the page with `cat`.

---

### page_context.py (inherited search result format)

**Status:** PASS

**Description:** Ran `cookbook/11_knowledge/06_docs_knowledge/page_context.py` on disposable pgvector with a fixture site, deterministic embeddings and a recording model.

**Result:** The direct tool returned scored sections. Context inherited the configured format and supplied the full page on both turns. The follow-up used the current, previous and combined questions.

---

### shared_tools.py (inherited search result format)

**Status:** PASS

**Description:** Ran `cookbook/11_knowledge/06_docs_knowledge/shared_tools.py` with `--refresh` and `--check` against the fixture site and called both tools through an in-process MCP client.

**Result:** Context inherited the configured format. MCP returned matching JSON and structured results with `confidence`. The filesystem read succeeded and the evaluation ranked the expected page first.

---

### shared_tools.py (registered search evaluation)

**Status:** PASS

**Description:** Ran `cookbook/11_knowledge/06_docs_knowledge/shared_tools.py` with `--refresh` and `--check "How do I create an agent?" /first-agent` using disposable pgvector, a one-page local site and a stub embedding endpoint.

**Result:** Published one page, printed the direct search and page body, then observed a second query embedding for evaluation. The report included a corpus revision, rank 1, HitRate@5 and MRR@10 of 1.0, and zero errors.

---

### shared_tools.py (worker and adapter regression)

**Status:** PASS

**Description:** Repeated `cookbook/11_knowledge/06_docs_knowledge/shared_tools.py --refresh` and `--check` with disposable PostgreSQL, a local page and stub embeddings after changing worker admission and tool dispatch.

**Result:** The registered search returned `/first-agent` at rank 1 with a corpus revision and zero errors.

---

### shared_tools.py (evaluation-only scheduling)

**Status:** PASS

**Description:** Ran `cookbook/11_knowledge/06_docs_knowledge/shared_tools.py` with `--refresh` and `--check` after removing the vector database scheduling callback. Used a local site, deterministic embeddings and disposable pgvector.

**Result:** The published page was retrieved at rank 1 with zero evaluation errors.

---
