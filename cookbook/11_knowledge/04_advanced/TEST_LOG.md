# Advanced retrieval checks

## 28 December 2026 · Named lessons

### custom_retriever.py, custom_chunking.py, knowledge_protocol.py, knowledge_tools.py, qdrant_retriever.py

**Status:** PASS (offline)

**Description:** Exercise tool calls with scripted replies and local retrieval.

**Result:** The handbook matched leave and sales requests and returned no result for an unrelated term. Expenses traced to HR paragraph two. The glossary supported both sync and async retrieval. The coffee search returned the low-acid passage and Qdrant returned the recipe. See [per-user checks](per_user_isolation/TEST_LOG.md).

## 2026-12-25 · In-memory retrieval

Both Python 3.12 environments passed the focused import and pattern
checks. Ruff, formatting and mypy checks were run in development.
These runs used actual in-memory vector search and simulated model
responses and remote inputs. No live service was tested.

### qdrant_retriever.py

**Status:** PASS (offline)

**Command:** `.venv/bin/python cookbook/11_knowledge/04_advanced/qdrant_retriever.py`

**Description:** Embedded and upserted a recipe, queried Qdrant directly and returned its payload through the custom retriever.

**Result:** The in-memory client returned the ingredient text to the agent and closed after the run. Development loaded the Qdrant package from the demo environment.

---

### custom_chunking.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Search a handbook split by paragraph. Entry point `python cookbook/11_knowledge/04_advanced/custom_chunking.py`.

**Result:** Both interpreters returned the expense rule with HR and paragraph 2 in the printed output. Used in-memory Qdrant and deterministic OpenAI embedding fixtures. The development interpreter used the demo Qdrant package. No live services.

---

## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `custom_chunking.py`
- `knowledge_tools.py`

**Description:** Imported each file from a temporary working directory in both development and demo environments with no credentials and network calls blocked.

**Result:** All listed files imported silently without writing files or requiring optional provider packages missing from these environments. The Knowledge regression suite passed 148 tests with provider substitutes. Live services and model outputs remain unverified.

---

## 2026-12-24 · Offline example checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The regression suite uses stand-ins for providers and
checks that the examples below do no work on import. Separate local checks used
`.venv` or `.venvs/demo` with network access blocked, placeholder embeddings and
intercepted model calls. Live services and generated answers remain unverified.
Paths below are relative to this folder.

### custom_retriever.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** The retriever returned the HR policy for a PTO query. The two model responses were intercepted.

---

### custom_chunking.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** With local Qdrant and placeholder embeddings, the custom reader returned HR paragraph 2 for the expense query.

---

### graph_rag.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Real import passed. No LightRAG server queries or model requests were made.

---

### knowledge_tools.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Constructed the tools and indexed the bundled guide with local Qdrant and placeholder embeddings. Intercepted the agent response.

---

### knowledge_protocol.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Exercised sync and async glossary lookups on two terms with the actual protocol and document class. Intercepted the agent response.

---

### prefix_search.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Verified both keyword searches use the same table, only one enables prefix matching and cleanup is called once. Real import passed. No PostgreSQL service was used.

---
