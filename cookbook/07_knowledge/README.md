# Knowledge

Give an agent a document to search before it answers. The first two examples
use the same [coffee guide](testing_resources/coffee.md) so you can compare
two ways to retrieve information.

## Run your first example

Install `qdrant-client` and `openai` in your Agno environment and set
`OPENAI_API_KEY`. Run from the repository root.

```bash
.venvs/demo/bin/python cookbook/07_knowledge/01_getting_started/01_basic_rag.py
.venvs/demo/bin/python cookbook/07_knowledge/01_getting_started/02_agentic_rag.py
```

Both use in-memory Qdrant. No database server is needed. The scripts send
sample text to OpenAI for embeddings and answers, which can incur charges.

| Mode | What happens before the answer |
| --- | --- |
| [Basic RAG](01_getting_started/01_basic_rag.py) | `add_knowledge_to_context=True` retrieves passages automatically. This example turns off the search tool. |
| [Agentic RAG](01_getting_started/02_agentic_rag.py) | `search_knowledge=True` gives the agent a tool to search when it needs more information. |

## Choose a guide

| Folder | What to try |
| --- | --- |
| [Getting started](01_getting_started/README.md) | Load a file, combine several sources or cite pages from a sitemap. |
| [Building blocks](02_building_blocks/README.md) | Explore chunking, hybrid search, filters, reranking and query transformation. |
| [Production](03_production/README.md) | Manage content, handle ingestion errors and separate tenants. |
| [Advanced](04_advanced/README.md) | Customize retrieval or compare [per-user isolation](04_advanced/07_per_user_isolation/README.md) across databases. |
| [Integrations](05_integrations/README.md) | Try a reader, cloud source, vector database or third-party retrieval service. |
| [DocsKnowledge](06_docs_knowledge/README.md) | Index a documentation site, search sections and read complete pages. |
| [Archive](09_archive/README.md) | Browse earlier examples for individual providers and techniques. |

Use development credentials and check the chosen example's setup before
running it. Some integrations keep indexed content or provision paid services.
