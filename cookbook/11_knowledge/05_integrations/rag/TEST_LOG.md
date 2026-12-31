# RAG checks

## 28 December 2026 · Named lessons

### agentic_rag_cohere.py, agentic_rag_with_lightrag.py

**Status:** PASS (offline)

**Description:** Verify hybrid search with simulated Cohere responses. Check upload and search modes separately with LightRAG substitutes.

**Result:** Reranked results reached the tool output. A skipped tool stopped the answer. The upload path finished without asking the model a question.

### recipe_search.py with local PostgreSQL · 24 December 2026

**Status:** PASS (offline, simulated model and embeddings)

**Description:** Ran `python cookbook/11_knowledge/05_integrations/rag/recipe_search.py --pgvector` with a disposable PostgreSQL 18.1 database in place of the development URL. Repeated with `--traditional` and with a local PDF in both modes.

**Result:** Both Python environments executed four real hybrid searches. The retrieved soup passage reached the model and the tea distractor stayed out. Each run removed its own table. A fifth run failed during generation and also removed its table. The earlier checks below used simulated database results.

---

### recipe_search.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Compare agentic and traditional recipe retrieval. Entry point `python cookbook/11_knowledge/05_integrations/rag/recipe_search.py`.

**Result:** Both interpreters passed 19 cases. Temporary LanceDB returned the soup passage before generation in traditional mode and after a tool call in agentic mode. A generated text PDF also worked. The demo interpreter used the development LanceDB and Arrow packages. PgVector constructed four hybrid queries with simulated session results and local storage. Checks covered name collisions, cleanup, empty indexes, missing results, failed generation and invalid files. No live PostgreSQL or OpenAI requests.

---

## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `agentic_rag_infinity_reranker.py`
- `local_rag_langchain_pixeltable.py`
- `local_rag_langchain_qdrant.py`

**Description:** Imported each file from a temporary working directory in both development and demo environments with no credentials and network calls blocked.

**Result:** All listed files imported silently without writing files or requiring optional provider packages missing from these environments. The Knowledge regression suite passed 148 tests with provider substitutes. Live services and model outputs remain unverified.

With simulated Pixeltable and Ollama, retrieval ran with or without the model server. Only the simulated available server led to an agent response request. Both runs cleaned up their own generated table.

---

## 2026-12-24 · Offline setup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The suite replaces provider libraries with stand-ins.
It checks that importing the scripts below does no work. No external services
or paid model calls were used. Paths are relative to this folder.

### agentic_rag_infinity_reranker.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** A simulated missing reranking score stopped execution before the agent ran. Real import skipped because infinity-client is absent.

---

### agentic_rag_with_lightrag.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Verified the upload flag runs ingestion only and query mode asks the agent without uploading again. A separate import with installed dependencies passed.

---

### local_rag_langchain_qdrant.py

**Status:** PASS (offline)

**Description:** Checked import behavior and example setup.

**Result:** Verified in-memory storage, the LangChain adapter inside Knowledge and closing the client. Real import skipped because Ollama is absent.

---

## 2026-12-24 · Offline import and cleanup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. These checks use stand-ins for providers. They verify
script behavior without running a live database, embedding or model request.
Paths below are relative to this folder.

### local_rag_langchain_pixeltable.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated insert failures targeted only the matching generated Pixeltable table for cleanup. The separate import with installed packages was skipped because an optional dependency was unavailable.

---

## Earlier checks

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/11_knowledge/05_integrations/rag --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations.

---

### agentic_rag_infinity_reranker.py

**Status:** SKIP

**Description:** Runtime execution was not performed in this relocation pass.

**Result:** Requires optional dependencies/services (for example `cohere` and a running Infinity server).

---

### agentic_rag_with_lightrag.py

**Status:** SKIP

**Description:** Runtime execution was not performed in this relocation pass.

**Result:** Requires optional dependencies/services (for example `wikipedia` package and LightRAG setup).

---

### local_rag_langchain_qdrant.py

**Status:** SKIP

**Description:** Runtime execution was not performed in this relocation pass.

**Result:** Requires optional dependencies/services (for example `ollama`, Qdrant, and LangChain extras).

---

### local_rag_langchain_pixeltable.py

**Status:** PASS

**Description:** Ingested the in-file notes into Pixeltable `agno_rag/docs` through `PixeltableVectorStore` (langchain-pixeltable 0.1.2, pixeltable 0.7.20) with local `sentence-transformers/all-MiniLM-L6-v2` embeddings, then searched with `Knowledge.search`. Ran `/tmp/agno-pxt/bin/python cookbook/11_knowledge/05_integrations/rag/local_rag_langchain_pixeltable.py` from a fresh virtualenv with those packages installed. No `OPENAI_API_KEY` and no Ollama server were available.

**Result:** The adapter created table `agno_rag/docs` and cosine embedding index `idx0` on column `embedding`. Inserted 3 rows. The query "How does an Agno agent search documents stored in Pixeltable?" returned the Agno / LangChainVectorDb chunk first. A second run dropped and recreated the table (still 3 rows). The script then reported that Ollama was not running and skipped the agent call. Exit code 0.

---

## 25 December 2026 · Hybrid search and reranking

### agentic_rag_cohere.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/05_integrations/rag/agentic_rag_cohere.py` with temporary LanceDB in development and demo. Anthropic and OpenAI requests used local HTTP fixtures. A stand-in Cohere client returned scores.

**Result:** Hybrid search sent three candidates to the reranker. Claude received only the Agents definition. The source and answer printed, the temporary directory closed and a separate skipped search exited clearly. Demo used local LanceDB and PyArrow from the development environment. No live service calls or model-quality checks.

---
