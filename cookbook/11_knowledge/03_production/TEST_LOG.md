# Production checks

## 28 December 2026 · Named lessons

### multi_tenant.py, knowledge_lifecycle.py, error_handling.py, tenant_agent_os.py

**Status:** PASS (offline)

**Description:** Run tenant retrieval, a price revision and a batch containing an empty policy in memory. Test the AgentOS factory with stand-ins.

**Result:** Each agent received only its own database name. Updating and removing the price changed the search results. Shipping was skipped and the other policies were searchable. No persistent Qdrant server or public website was used.

## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `multi_source_rag.py`
- `knowledge_lifecycle.py`
- `multi_tenant.py`
- `tenant_agent_os.py`
- `error_handling.py`
- `allowed_hosts.py`

**Description:** Imported each file from a temporary working directory in both development and demo environments with no credentials and network calls blocked.

**Result:** All listed files imported silently without writing files or requiring optional provider packages missing from these environments. The Knowledge regression suite passed 148 tests with provider substitutes. Live services and model outputs remain unverified.

Ran 02 twice against in-memory Qdrant with fixed embeddings. The menu search showed $4, then only the revised $5 price, then no matches.

---

## 2026-12-24 · Offline example checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The regression suite uses stand-ins for providers and
checks that the examples below do no work on import. Separate local checks used
`.venv` or `.venvs/demo` with network access blocked, placeholder embeddings and
intercepted model calls. Live services and generated answers remain unverified.
Paths below are relative to this folder.

### multi_source_rag.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Real import passed. The external PDF, embeddings and agent were not requested.

---

### knowledge_lifecycle.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Simulated the lifecycle and checked the duplicate flag and removal order. An exploratory in-memory run showed that changing the text under the same name can leave two searchable prices. Ran the revised script twice with real in-memory Qdrant and fixed embeddings, with network connections blocked. Each run found only the $4 price, then only $5, then no results.

---

### multi_tenant.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** In-memory Qdrant returned one document per tenant. North retrieved PostgreSQL and South retrieved DynamoDB. Agent responses were intercepted.

---

### tenant_agent_os.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Started the app factory with a temporary SQLite catalog and the Qdrant existence check stubbed. The in-process client received HTTP 200 from /config and /docs. Both agents and both knowledge instances were present.

---

### error_handling.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** With local Qdrant, the script skipped Shipping and listed completed entries for Refunds and Returns.

---

### allowed_hosts.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** The real WebsiteReader skipped the excluded host. Only docs.agno.com reached the stubbed page fetch. Temporary LanceDB was used with a placeholder embedding.

---

### knowledge_lifecycle.py

**Status:** PASS (local, 2026-12-25)

**Description:** Read the catalog and vectors after insertion, revision and removal.

**Result:** Across two fresh Qdrant runs the original $4 price was replaced by $5 and the final vector search was empty. Embeddings were simulated. Verified with the development and demo interpreters with external connections blocked.

---

### multi_tenant.py

**Status:** PASS (local, 2026-12-25)

**Description:** Search a shared local Qdrant collection directly and through both agents.

**Result:** Inspected the tool results sent to each model. North saw only PostgreSQL and South only DynamoDB. Embeddings and streaming responses were simulated. Verified with the development and demo interpreters with external connections blocked.

---
