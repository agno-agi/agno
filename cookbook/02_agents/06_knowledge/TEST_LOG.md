# Test Log -- 06_knowledge

## 28 December 2026 · Local search and retrieval

**PASS** [custom_retriever.py](custom_retriever.py) initially required OpenAI on the local path. After deferring agent creation, `--search` found Python and Rust and returned an empty list for Ruby with the provider and LanceDB imports disabled. The model path received the Python article. [references_format.py](references_format.py) returned the recipe and raised on a simulated provider failure.

Both interpreters ran all eight scripts offline with scripted model responses, fixture embeddings and simulated rankings. The demo interpreter used the development installation for missing LanceDB dependencies. Checked tool retrieval versus up-front context, both cuisine filters, support article selection and multilingual notes. External provider behavior, model downloads and ranking quality remain unverified.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### custom_retriever.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/06_knowledge/custom_retriever.py` from the repository root.

**Result:** The Python article reached the model through the knowledge tool. A direct search matched Rust regardless of case. A missing title and a zero limit returned no results.

---

## 25 December 2026 · Agent guide checks

The development and demo interpreters imported the listed scripts without credentials, stdout or working-directory changes. Tests ran in temporary directories with network access blocked and simulated provider replies. Live model behavior and external data remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [agentic_rag.py](agentic_rag.py) | PASS (offline) | Two simulated embedding requests and a real temporary LanceDB hybrid search returned the lime instruction in the model request. The demo interpreter used the development environment's local LanceDB dependencies. No table remained after the run. |

## 2026-12-24 · Offline retrieval checks

Both development and demo environments imported the examples in this check without credentials. No agents or indexes were created at import. In the development environment, an offline harness ran the scripts listed in this table twice with network access blocked, fixed embeddings and scripted model responses. Each run used a real temporary LanceDB table and removed it on exit. Live provider behavior and model decisions remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [agentic_rag.py](agentic_rag.py) | PASS (offline) | The first request offered the search tool. A real hybrid search returned the lime instruction for the second request. |
| [agentic_rag_with_reasoning.py](agentic_rag_with_reasoning.py) | PASS (offline) | Async ingestion and search sent Testing and Review to the Cohere adapter. Both reached the model and the `analyze` tool ran. The Cohere SDK, embeddings and ranking were simulated. |
| [agentic_rag_with_reranking.py](agentic_rag_with_reranking.py) | PASS (offline) | Three candidates reached the Cohere adapter. With simulated scores, only Reset links reached the model. The real Cohere SDK and ranking quality remain unverified. |
| [knowledge_filters.py](knowledge_filters.py) | PASS (offline) | With cuisine metadata and an in-memory catalog, the fixed search returned only Thai soup. The tool request for `italian` returned only minestrone. |
| [references_format.py](references_format.py) | PASS (offline) | The search result printed by the script matched the tool message and parsed as YAML with a Coconut soup entry. |
| [traditional_rag.py](traditional_rag.py) | PASS (offline) | The first request included the lime instruction in its references and offered no search tool. |

Related unit tests passed.

```bash
python -m pytest -q libs/agno/tests/unit/agent/test_agent_knowledge.py \
    libs/agno/tests/unit/agent/test_knowledge_retriever_tool_priority.py \
    libs/agno/tests/unit/knowledge/test_knowledge_filter_validation.py \
    libs/agno/tests/unit/knowledge/test_search_result_format.py
```

## 2026-12-24 · Multilingual retrieval

Imported each script without credentials or working-directory changes. The development interpreter ran the examples with network access blocked and scripted responses. Each example ran twice in an isolated working directory. Vector search used real temporary LanceDB tables with fixed embeddings. All temporary tables were removed. Live provider behavior and model choices remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [rag_custom_embeddings.py](rag_custom_embeddings.py) | PASS (offline) | Inserted ten distinct notes into a real temporary LanceDB table. The Sentence Transformers stand-ins supplied embeddings and scores. The reranker received all ten candidates and returned five skincare results across five languages. The actual models, downloads and ranking quality remain unverified. |

## Earlier results

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### agentic_rag.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates agentic rag. Ran successfully and produced expected output.
**Result:** Completed successfully in 18s.

---

### agentic_rag_with_reasoning.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates agentic rag with reasoning. Failed due to missing dependency: ModuleNotFoundError: No module named 'cohere'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### agentic_rag_with_reranking.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates agentic rag with reranking. Failed due to missing dependency: ModuleNotFoundError: No module named 'cohere'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### custom_retriever.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates custom retriever. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### knowledge_filters.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates knowledge filters. Ran successfully and produced expected output.
**Result:** Completed successfully in 14s.

---

### rag_custom_embeddings.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates rag custom embeddings. Failed due to missing dependency: ModuleNotFoundError: No module named 'sentence_transformers'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### references_format.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates references format. Ran successfully and produced expected output.
**Result:** Completed successfully in 13s.

---

### traditional_rag.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates traditional rag. Ran successfully and produced expected output.
**Result:** Completed successfully in 12s.

---
