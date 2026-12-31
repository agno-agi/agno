# Website ingestion test log

## 31 December 2026 · Offline checks

### knowledge.py, knowledge_agent.py, server.py, documentation.py, product.py, representative.py, by_topic.py, single_page.py, refresh.py

**Status:** PASS

**Description:** Ran all nine entry points with temporary SQLite and LanceDB storage. Intercepted ingestion, model responses and the web server launch.

**Result:** The scripts made six sync and two async ingestion calls. The agent requested a response and the server built the app for localhost. All nine import checks passed.

---

Ran from `cookbook/11_knowledge/07_website_ingestion/` with Python 3.12 and the local package installed with the `os,openai,mcp,lancedb,website` extras. Live runs used OpenAI selection where configured and OpenAI embeddings. Counts reflect one snapshot of the sites. The ingestion scripts shared the User Guide database.

### `knowledge.py`

**Status:** PASS

**Description:** Build a collection from the Agno documentation.

**Result:** Found 4,163 candidates. Indexed 25 pages in a clean SQLite and LanceDB collection with no failed pages.

---

### `knowledge_agent.py`

**Status:** PASS

**Description:** Search the collection from a separate agent.

**Result:** A fresh Python process searched the index and streamed a getting-started answer citing the personal agent guide.

---

### `server.py`

**Status:** PASS

**Description:** Exercise AgentOS, Super Agent, refresh and restart.

**Result:** Uvicorn served health, agents and teams. A live Knowledge Agent run searched the existing collection and cited a tool example. Super Agent used ingest_url to add the tool call limit page. The HTTP refresh returned 202. All 26 pages survived a restart and Super Agent skipped the unchanged page.

---

### `documentation.py`

**Status:** PASS

**Description:** Discover documentation and rank it locally.

**Result:** Read llms.txt and sitemap.xml. Indexed 20 and skipped 5 unchanged pages.

---

### `product.py`

**Status:** PASS

**Description:** Index a product website.

**Result:** Indexed five pages from www.agno.com including setup, running agents and the SDK.

---

### `representative.py`

**Status:** PASS

**Description:** Choose a representative sample with a model.

**Result:** Selected ten representative pages. Indexed one new page and skipped nine.

---

### `by_topic.py`

**Status:** PASS

**Description:** Focus selection on teams and workflows.

**Result:** Added four team and workflow pages and skipped one unchanged page.

---

### `single_page.py`

**Status:** PASS

**Description:** Refresh one Markdown page.

**Result:** Fetched the exact Markdown URL previously added by Super Agent. Skipped the unchanged page.

---

### `refresh.py`

**Status:** PASS

**Description:** Repeat asynchronous ingestion.

**Result:** The second async run skipped all three unchanged pages.

---

### Live Teams section refresh

**Status:** PASS

**Description:** Ingest `https://docs.agno.com/teams` twice with a three-page budget, local embeddings, SQLite and LanceDB.

**Result:** The section had nine candidates and no landing page. The first run indexed the Teams overview, building teams and basic team examples. The second skipped all three. Neither run had failures.

---

## Selection quality

Compared two separate 25-page collections using the same extraction, embedding and retrieval pipeline. One used model selection with no topic. The other used the first 25 sitemap URLs. Both indexed all 25. Checked the four highest search results per question and asked an agent to answer the six questions with citations from each collection.

| Question | Evidence in the model-selected collection | First 25 sitemap entries |
| --- | --- | --- |
| What is Agno? | [SDK overview](https://docs.agno.com/features/sdk/overview) | Platform overview and AgentOS introduction |
| How do I build my first agent? | [SDK setup](https://docs.agno.com/sdk/setup) | First-agent guide and local server example |
| How do I add tools? | [Tools](https://docs.agno.com/tools/overview) covered functions and toolkits | One MCP example |
| How do I give an agent knowledge? | [Knowledge](https://docs.agno.com/knowledge/overview) covered attaching the collection | The agent found the Control Plane page but could not explain how to attach knowledge |
| How do I run it with AgentOS? | [AgentOS](https://docs.agno.com/agent-os/introduction) and [guide](https://docs.agno.com/guide) appeared in retrieval | Local setup guide |
| How do agents and teams differ? | [Agents](https://docs.agno.com/agents/overview) and [teams](https://docs.agno.com/teams/overview) covered delegation | Components overview |

Two further 15-page selections for multi-agent teams and workflows versus embeddings and retrieval had no URLs in common. These are qualitative checks from one run. Selection and answers can vary.
