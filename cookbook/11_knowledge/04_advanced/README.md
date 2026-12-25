# Advanced knowledge patterns

Start with a custom retriever over a short staff handbook. Install `openai`
and set `OPENAI_API_KEY`. OpenAI embeddings and model responses can incur charges.

```bash
.venv/bin/python cookbook/11_knowledge/04_advanced/01_custom_retriever.py
```

| Example | What to try |
| --- | --- |
| [Custom retriever](01_custom_retriever.py) | Use query keywords to select a department's handbook entry. Try a query with no matching words. |
| [Custom chunking](02_custom_chunking.py) | Split a handbook on blank lines. Inspect the paragraph number and department returned for expenses. |
| [Graph retrieval](03_graph_rag.py) | Compare related drinks in a graph built by a local LightRAG server. |
| [Knowledge tools](04_knowledge_tools.py) | Let the agent search the coffee guide and recommend a low-acid brewing method. |
| [Knowledge protocol](05_knowledge_protocol.py) | Wrap a glossary with synchronous and asynchronous retrieval. |
| [Prefix search](06_prefix_search.py) | Compare standard and prefix keyword matches in the same temporary PgVector table. |
| [Per-user isolation](07_per_user_isolation/README.md) | Compare private and shared notes with an unscoped search across 18 vector backends. |

## Query Qdrant directly

The [Qdrant retriever](08_qdrant_retriever.py) builds a small collection in memory
and returns recipe payloads directly to the agent. Install `qdrant-client`
and `openai` and set `OPENAI_API_KEY`. The recipe and question go to OpenAI.

```bash
.venv/bin/python cookbook/11_knowledge/04_advanced/08_qdrant_retriever.py
```

Look for the query and the ingredient list. Change the recipe to see how
the answer follows the stored payload.

## Follow a chunk back to its paragraph

```bash
.venv/bin/python cookbook/11_knowledge/04_advanced/02_custom_chunking.py
```

Look for `HR paragraph 2` and the expense approval rule. The custom splitter copies the department into every chunk and adds a paragraph number. This example uses an in-memory Qdrant collection and OpenAI embeddings.

## Setup by example

- 02 and 04 use `qdrant-client` in memory. The local client may warn that payload indexes have no effect.
- 03 uses a dedicated LightRAG server on port 9621. Configure authentication
  as described in [RAG integrations](../05_integrations/rag/README.md).
  Upload the guide once, then wait for the server to finish indexing
  `coffee.md` before running the query. The server keeps the graph and
  its configured models may incur charges.
- 06 needs `pgvector`, `sqlalchemy` and `psycopg[binary]`. Start
  `./cookbook/scripts/run_pgvector.sh` against a development database.
  The script attempts to remove its generated table on exit.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/rag/agentic_rag_with_lightrag.py --upload
# Wait for indexing in LightRAG.
.venv/bin/python cookbook/11_knowledge/04_advanced/03_graph_rag.py
```
