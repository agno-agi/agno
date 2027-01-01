# Website Knowledge test log

### website_agent.py --refresh

**Status:** PASS

**Description:** Replayed Agno.com discovery with captured public files and locally generated Markdown in an isolated PostgreSQL 18 database with pgvector 0.8.1. Used deterministic local embeddings.

**Result:** Published 911 distinct pages and 2,580 chunks. A repeat async refresh reported unchanged and made no additional embedding calls. Live discovery separately returned 911 unique citation URLs. Six representative pages were downloaded live, including the Markdown-only /start.md.

---

### website_agent.py --search

**Status:** PASS

**Description:** Ran the search and read commands against the same local database.

**Result:** Hybrid search returned a page about the free plan. The read tool returned its Markdown at the requested revision. Ranking quality with a hosted embedder was not evaluated.

---

### website_agent.py

**Status:** PASS

**Description:** Exercised the Agent with a scripted model and the published index.

**Result:** The agent called read_page for /start.md and received the setup guide. No paid calls were made.

---

### website_agent.py

**Status:** PASS

**Description:** Ran the example's Agent with a recording model against a restored PostgreSQL website index and saved query embeddings. Checked sync and async turns, then invoked the search and read tools.

**Result:** One excerpt message preceded the question in both runs. The wrapped message contained 12,054 characters within the 16,000-character budget. The read returned the revision from search. No live answer generation was used.

---
