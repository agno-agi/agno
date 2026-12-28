# Building blocks checks

## 28 December 2026 · Named lessons

### chunking_strategies.py, csv_rows.py, code_chunking.py, metadata_filters.py, agentic_filtering.py, reranking.py, knowledge_level_reranking.py, mmr_diverse_results.py

**Status:** PASS (offline)

**Description:** Compare three chunk sizes, two code splitting modes and a multiline CSV row. Use in-memory Qdrant with simulated embeddings, reranking and responses.

**Result:** The CSV kept its quoted line break. Filtering separated draft and published policies. The two reranking examples passed three and six candidates respectively. MMR ran with fixed vectors, so this check does not assess ranking quality. Code splitting used locally cached grammars.

### chunking_strategies.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Compare chunk boundaries in the coffee guide. Entry point `python cookbook/11_knowledge/02_building_blocks/chunking_strategies.py`.

**Result:** Both environments produced 6 fixed, 7 recursive and 6 document chunks at the default size. A target of 150 produced 11, 14 and 14. A target of 600 produced 3 of each. Simulated agentic breakpoints and invalid-response fallback passed. Markdown and semantic dependencies were unavailable. No live calls.

---

### csv_rows.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Keep a quoted multiline field together. Entry point `python cookbook/11_knowledge/02_building_blocks/csv_rows.py`.

**Result:** The demo environment read two records at logical rows 2 and 3. The unmodified development environment failed to import `aiofiles`. Replaying with the demo environment’s `aiofiles` on the search path produced the same two records. Neither contained the header. No provider calls.

---

### knowledge_level_reranking.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Inspect a candidate pool before and after reranking. Entry point `python cookbook/11_knowledge/02_building_blocks/knowledge_level_reranking.py`.

**Result:** With local Qdrant, synthetic OpenAI responses and a stand-in for the missing Cohere SDK, both direct and agentic searches reranked six candidates and returned two. Missing scores stopped the script before the agent ran. The development interpreter borrowed the demo Qdrant package. No live services.

---

## 2026-12-24 · Offline verification

**Status:** PASS (offline imports)

- `hybrid_search.py`
- `reranking.py`
- `agentic_filtering.py`
- `embedders.py`
- `knowledge_level_reranking.py`
- `mmr_diverse_results.py`
- `mmr_with_elasticsearch.py`

**Description:** Imported each file from a temporary working directory in both development and demo environments with no credentials and network calls blocked.

**Result:** All listed files imported silently without writing files or requiring optional provider packages missing from these environments. The Knowledge regression suite passed 148 tests with provider substitutes. Live services and model outputs remain unverified.

Ran 03 and 07 twice each against in-memory Qdrant with fixed embeddings and a simulated Cohere client. The client received three desserts and six coffee passages respectively. Both printed scores. Agent output was intercepted.

### chunking_strategies.py

**Status:** PASS (local run)

**Result:** Both environments printed counts and coffee guide excerpts for fixed-size, recursive and document chunking. No optional flags were used.

---

## 2026-12-24 · Offline example checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. The regression suite uses stand-ins for providers and
checks that the examples below do no work on import. Separate local checks used
`.venv` or `.venvs/demo` with network access blocked, placeholder embeddings and
intercepted model calls. Live services and generated answers remain unverified.
Paths below are relative to this folder.

### chunking_strategies.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Ran all three default strategies on the bundled guide. Fixed, recursive and document splitting produced 6, 7 and 6 chunks. The optional strategies were not run.

---

### hybrid_search.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Ran the three Qdrant search modes locally with placeholder dense and sparse embeddings. Each returned two documents. No ranking-quality claim.

---

### reranking.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked quiet import with stand-ins. Real import skipped because the Cohere SDK was unavailable.

---

### filtering.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Two simulated insert failures used different table names and triggered cleanup. Real import passed. No PostgreSQL service was used.

---

### agentic_filtering.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Ran with Qdrant and an in-memory catalog. The sample content exposed course and cuisine. The agent response was intercepted.

---

### embedders.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** The initial import used stand-ins. On 25 December 2026, ran `python cookbook/11_knowledge/02_building_blocks/embedders.py` twice in each environment using the cached Ollama SDK, local Qdrant and intercepted HTTP requests. Both collections returned the cold brew passage for the no-heat query. Each run used six fixture responses. No live model or download was involved.

---

### knowledge_level_reranking.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked quiet import with stand-ins. Real import skipped because the Cohere SDK was unavailable.

---

### mmr_diverse_results.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Checked the local MMR path with placeholder embeddings. Qdrant retrieved six candidates for three requested results. Ranking quality was outside this check.

---

### mmr_with_pgvector.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Two simulated insert failures used different table names and triggered cleanup. Real import passed. No PostgreSQL service was used.

---

### mmr_with_elasticsearch.py

**Status:** PASS (offline)

**Description:** Checked import behavior and the script pattern.

**Result:** Two simulated insert failures used different index names and triggered cleanup. Real import skipped because the Elasticsearch SDK was unavailable.

---

## 2026-12-24 · Offline import and cleanup checks

Run `.venv/bin/python -m pytest -q cookbook/scripts/tests/test_knowledge_imports.py`
from the repository root. These checks use stand-ins for providers. They verify
script behavior without running a live database, embedding or model request.
Paths below are relative to this folder.

### recency_boost.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### hyde_query_transformer.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

### hyde_with_hybrid_search.py

**Status:** PASS (offline)

**Description:** Verified quiet import and storage isolation. The HyDE model object and the agent both use the Terra model ID.

**Result:** Two simulated failures used different storage names and invoked cleanup on the run’s own database object. A separate network-blocked import with installed packages also passed.

---

## 25 December 2026 · Chunking, filters and query transformation

Development and demo interpreters ran the commands in [README.md](README.md) with isolated inputs. All imports were quiet. For the PgVector examples, SQLAlchemy compiled inserts and searches against a session fixture. Table operations and OpenAI responses were simulated. Each example refused a simulated table collision and ran cleanup on a skipped search. No PostgreSQL connection, live model, hosted data or ranking quality check.

### filtering.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/02_building_blocks/filtering.py` and the variations above.

**Result:** Six searches compiled with real PgVector. Dictionary matches were evaluated locally. The four expression predicates ran against SQLite JSON. The agent received mango rice only.

---

### hyde_query_transformer.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/02_building_blocks/hyde_query_transformer.py` and the variations above.

**Result:** The first search used the original question. The comparison and agent tool used the generated passage. Empty model output fell back to the original question.

---

### hyde_with_hybrid_search.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/02_building_blocks/hyde_with_hybrid_search.py` and the variations above.

**Result:** The printed search text matched the question and passage used for the hybrid retrieval. Both full-text and vector operations were present in the compiled SQL. Empty output fell back to the original query.

---

### code_chunking.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/02_building_blocks/code_chunking.py` and the variations above.

**Result:** Chonkie 1.7.0 parsed the actual Workflow.run source with locally cached Tree-sitter 1.14.3 grammars. Character and line modes produced 20 and 13 chunks. The custom tokenizer preserved blank lines and line endings. No downloads.

---

### pdf_chunking.py

**Status:** PASS (offline)

**Description:** `python cookbook/11_knowledge/02_building_blocks/pdf_chunking.py recipes.pdf` and the variations above.

**Result:** A two-page pypdf fixture produced 3 fixed, 3 document, 4 recursive and 3 agentic chunks. All four strategies retrieved a Thai curry passage with a simulated agent. Split positions for agentic mode used a model fixture.

---

### metadata_filters.py

**Status:** PASS (local, 2026-12-25)

**Description:** Search for the laptop policy with no filter and then by publication status.

**Result:** Two fresh Qdrant runs each returned both entries, then only the published two-week policy and only the draft four-week policy. Embeddings were simulated. Verified with the development and demo interpreters with external connections blocked.

---

### hybrid_search.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run dense, keyword and hybrid search on the same menu.

**Result:** All three in-memory Qdrant searches returned CB-12. Dense and sparse vectors were fixtures. This checks routing and retrieval only. Verified with the development and demo interpreters with external connections blocked.

---

### mmr_diverse_results.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare the first three search results in local Qdrant.

**Result:** A controlled embedding fixture yielded three near-duplicates initially and one after MMR. A simulated agent call retrieved the coffee notes. Verified with the development and demo interpreters with external connections blocked.

---
