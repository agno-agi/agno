## 2026-12-24 · Offline example checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The regression suite uses stand-ins for providers and
checks that the examples below do no work on import. Separate local checks used
`.venv` or `.venvs/demo` with network access blocked, placeholder embeddings and
intercepted model calls. Live services and generated answers remain unverified.
Paths below are relative to this folder.

### 01_chunking_strategies.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Ran all three default strategies on the bundled guide. Fixed, recursive and document splitting produced 6, 7 and 6 chunks. The optional strategies were not run.

---

### 02_hybrid_search.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Ran the three Qdrant search modes locally with placeholder dense and sparse embeddings. Each returned two documents. No ranking-quality claim.

---

### 03_reranking.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked quiet import with stand-ins. Real import skipped because the Cohere SDK was unavailable.

---

### 04_filtering.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Two simulated insert failures used different table names and triggered cleanup. Real import passed. No PostgreSQL service was used.

---

### 05_agentic_filtering.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Ran with Qdrant and an in-memory catalog. The sample content exposed course and cuisine. The agent response was intercepted.

---

### 06_embedders.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked quiet import with stand-ins. Real import skipped because the Ollama SDK was unavailable.

---

### 07_knowledge_level_reranking.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked quiet import with stand-ins. Real import skipped because the Cohere SDK was unavailable.

---

### 08_mmr_diverse_results.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked the local MMR path with placeholder embeddings. Qdrant retrieved six candidates for three requested results. Ranking quality was outside this check.

---

### 09_mmr_with_pgvector.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Two simulated insert failures used different table names and triggered cleanup. Real import passed. No PostgreSQL service was used.

---

### 10_mmr_with_elasticsearch.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Two simulated insert failures used different index names and triggered cleanup. Real import skipped because the Elasticsearch SDK was unavailable.

---

## 2026-12-24 · Offline import and cleanup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. These checks use stand-ins for providers. They verify
script behavior without running a live database, embedding or model request.
Paths below are relative to this folder.

### 11_recency_boost.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### 12_hyde_query_transformer.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### 13_hyde_with_hybrid_search.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation. The HyDE model object and the agent both use the Terra model ID.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---
