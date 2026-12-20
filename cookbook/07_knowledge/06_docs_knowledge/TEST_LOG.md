# DocsKnowledge cookbook checks

Ran the scripts in this directory against disposable PostgreSQL with pgvector.
The harness supplied deterministic OpenAI embedding responses and a one-page
site. It exercised the chat examples' search and filesystem tools in place of
live model calls and used TestClient in place of a listening AgentOS server.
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

**Result:** The in-process API listed the published page and source.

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

**Description:** Develop locally.

**Result:** A loopback HTTP server served the index and its relative Markdown link.

---
