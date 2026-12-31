# Knowledge

How long should cold brew steep? Start by checking what an agent could
learn from one passage of the [coffee guide](assets/coffee.md).
Run the [quickstart](00_quickstart/) from the repository root with Agno
installed. It works offline without an API key.

```bash
.venvs/demo/bin/python cookbook/11_knowledge/00_quickstart/inspect_passages.py
```

The first passage ends at the heading **Cold Brew**. The second includes
the answer, **12–24 hours**. The reader split the same document twice.
Changing the chunk size kept the heading and the brewing time together.

## Give the guide to an agent

Compare two ways to retrieve information from the same guide.

Install `qdrant-client` and `openai` in your Agno environment and set
`OPENAI_API_KEY`. Run from the repository root.

```bash
.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/basic_rag.py
.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/agentic_rag.py
```

Both use in-memory Qdrant. No database server is needed. The scripts send
sample text to OpenAI for embeddings and answers, which can incur charges.

| Mode | What happens before the answer |
| --- | --- |
| [Basic RAG](01_getting_started/basic_rag.py) | `add_knowledge_to_context=True` retrieves passages automatically. This example turns off the search tool. |
| [Agentic RAG](01_getting_started/agentic_rag.py) | `search_knowledge=True` gives the agent a tool to search when it needs more information. |

## Choose a guide

| Folder | What to try |
| --- | --- |
| [Quickstart](00_quickstart/README.md) | Inspect what fits in a single passage before indexing a document. |
| [Getting started](01_getting_started/README.md) | Load a file, combine several sources or cite pages from a sitemap. |
| [Building blocks](02_building_blocks/README.md) | Explore chunking, hybrid search, filters, reranking and query transformation. |
| [Production](03_production/README.md) | Manage content, handle ingestion errors and separate tenants. |
| [Advanced](04_advanced/README.md) | Customize retrieval or compare [per-user isolation](04_advanced/per_user_isolation/README.md) across databases. |
| [Integrations](05_integrations/README.md) | Try a reader, cloud source, vector database or third-party retrieval service. |
| [DocsKnowledge](06_docs_knowledge/README.md) | Index a documentation site, search sections and read complete pages. |
| [Website ingestion](07_website_ingestion/README.md) | Select pages, refresh a local index and serve a Knowledge Agent with SQLite and LanceDB. |
| [Archive](09_archive/README.md) | Browse earlier examples for individual providers and techniques. |

Use development credentials and check the chosen example's setup before
running it. Some integrations keep indexed content or provision paid services.
