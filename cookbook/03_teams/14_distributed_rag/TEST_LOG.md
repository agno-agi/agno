# Distributed retrieval test log

## 28 December 2026 · Compare search methods

**PASS** Replayed all three scripts in both interpreters with scripted responses, embeddings and reranking. Used temporary LanceDB tables and a substitute for PgVector. Both sync and async runs exercised the alternate menu or advanced prompt. Verified selection of the soup or curry recipe, the extra kitchen notes and cleanup paths. No live PostgreSQL or Cohere connections.

## 27 December 2026 · Offline replay

**PASS** · Checked the following scripts offline.

- [distributed_rag_lancedb.py](distributed_rag_lancedb.py)
- [distributed_rag_pgvector.py](distributed_rag_pgvector.py)

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Team knowledge and learning

Development and demo interpreters imported each listed script in a fresh process without credentials or working-directory changes. Each example ran twice per combination of sync or async and default or `--menu`. Fixed embeddings and scripted model responses exercised local LanceDB tables. No PostgreSQL service was used. The demo interpreter used the development environment's installed LanceDB packages. External calls were blocked. Live provider decisions, service behavior and billing remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [distributed_rag_pgvector.py](distributed_rag_pgvector.py) | PASS (offline) | The real adapter was constructed without a connection. Temporary LanceDB tables supplied one recipe or three with `--menu`. Simulated cleanup targeted only new tables and ran after an injected error. Missing configuration and table collision stopped safely. |
| [distributed_rag_lancedb.py](distributed_rag_lancedb.py) | PASS (offline) | The recipe reader found all three recipes. The tips reader found both notes in a separate hybrid table. Both were followed by writing and review. |

## 2026-12-24 · Offline team checks

Both development and demo environments imported the examples in this check without credentials. No agents or indexes were created at import. In the development environment, an offline harness ran the scripts listed in this table with network access blocked, fixed embeddings and scripted model responses. Each script ran twice for each combination of sync or async and the default or alternate prompt. LanceDB search used local tables. The harness simulated the PostgreSQL connection, PostgreSQL table operations and Cohere SDK. Live provider behavior and model decisions remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [distributed_rag_pgvector.py](distributed_rag_pgvector.py) | PASS (offline) | Constructed the PgVector adapters without connecting. A local LanceDB substitute returned one result per reader or all three for `--menu`. Checked unique table names and simulated cleanup after success and an injected error. A missing URL and an existing table stopped the run before any cleanup. |
| [distributed_rag_lancedb.py](distributed_rag_lancedb.py) | PASS (offline) | The Recipe Reader retrieved three recipes and the Tips Reader found the two kitchen notes in separate temporary tables. The team delegated to all four members for the soup and `--menu` questions. |
| [distributed_rag_with_reranking.py](distributed_rag_with_reranking.py) | PASS (offline) | The reranker saw three candidates. Simulated scores selected tom kha gai for the default question and curry paste for `--advanced`. The second reader found both notes in a separate index. All four members ran. |

Related unit tests passed.

```bash
python -m pytest -q libs/agno/tests/unit/team/test_knowledge_retriever_tool_priority.py
```

## Validation run 2026-02-15T00:42:00

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### distributed_rag_with_reranking.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/knowledge/reranker/cohere.py", line 8, in <module>
    from cohere import Client as CohereClient
ModuleNotFoundError: No module named 'cohere'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/14_distributed_rag/distributed_rag_with_reranking.py", line 13, in <module>
    from agno.knowledge.reranker.cohere import CohereReranker
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/knowledge/reranker/cohere.py", line 10, in <module>
    raise ImportError("cohere not installed, please run pip install cohere")
ImportError: cohere not installed, please run pip install cohere

---

### distributed_rag_lancedb.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 8, in <module>
    import lancedb
ModuleNotFoundError: No module named 'lancedb'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/14_distributed_rag/distributed_rag_lancedb.py", line 15, in <module>
    from agno.vectordb.lancedb import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/__init__.py", line 1, in <module>
    from agno.vectordb.lancedb.lance_db import LanceDb, SearchType
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/vectordb/lancedb/lance_db.py", line 11, in <module>
    raise ImportError("`lancedb` not installed. Please install using `pip install lancedb`")
ImportError: `lancedb` not installed. Please install using `pip install lancedb`

---

### distributed_rag_pgvector.py

**Status:** PASS

**Description:** Cookbook execution attempt

**Result:** Distributed PgVector RAG Demo
===================================
DEBUG ********** Team ID: distributed-pgvector-rag-team **********              
DEBUG ***** Session ID: d2cee3b4-c1cb-4135-9163-a2f0a8e8c073 *****              
DEBUG Creating new TeamSession: d2cee3b4-c1cb-4135-9163-a2f0a8e8c073            
DEBUG *** Team Run Start: 670b19a4-0ad4-4b1d-a853-e8a15064d7dc ***              
DEBUG Processing tools for model                                                
DEBUG Added tool delegate_task_to_member                                        
DEBUG ------------------ OpenAI Response Start -------------------              
DEBUG -------------------- Model: gpt-5-mini ---------------------              
DEBUG ========================== system ==========================              
DEBUG You coordinate a team of specialized AI agents to fulfill the user's      
      request. Delegate to members when their expertise or tools are needed. For
      straightforward requests you can handle directly — including using your   
      own tools — respond without delegating.                                   
                                                                                


---
