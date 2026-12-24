# Building Blocks

Core components you can configure to customize knowledge behavior.

## Prerequisites

1. Start the backend used by the example. Run `./cookbook/scripts/run_qdrant.sh`, `./cookbook/scripts/run_pgvector.sh` (09 and 11–13), or `./cookbook/scripts/run_elasticsearch.sh` (10).
2. Set `OPENAI_API_KEY` environment variable
3. For reranking: set `COHERE_API_KEY` environment variable

## Examples

| File | What It Shows |
|------|---------------|
| [01_chunking_strategies.py](./01_chunking_strategies.py) | All chunking strategies compared on the same document |
| [02_hybrid_search.py](./02_hybrid_search.py) | Vector, keyword, and hybrid search side by side |
| [03_reranking.py](./03_reranking.py) | Two-stage retrieval with Cohere reranking |
| [04_filtering.py](./04_filtering.py) | Dict filters, FilterExpr, and metadata tagging |
| [05_agentic_filtering.py](./05_agentic_filtering.py) | Agent-driven dynamic filter selection |
| [06_embedders.py](./06_embedders.py) | Comparing OpenAI and Ollama embedders |
| [07_knowledge_level_reranking.py](./07_knowledge_level_reranking.py) | Reranking at the knowledge level |
| [08_mmr_diverse_results.py](./08_mmr_diverse_results.py) | Diversifying results with maximal marginal relevance |
| [09_mmr_with_pgvector.py](./09_mmr_with_pgvector.py) | Diversifying PgVector results |
| [10_mmr_with_elasticsearch.py](./10_mmr_with_elasticsearch.py) | Diversifying Elasticsearch results |
| [11_recency_boost.py](./11_recency_boost.py) | How a revised expense policy moves up the results |
| [12_hyde_query_transformer.py](./12_hyde_query_transformer.py) | Comparing a question with a hypothetical answer as a query |
| [13_hyde_with_hybrid_search.py](./13_hyde_with_hybrid_search.py) | Keeping the original question in hybrid search |

Examples 11–13 print a fresh PgVector table name for each run. They attempt
to drop that table when the demo exits. The database and schema remain.
These examples use OpenAI embeddings and model calls, which can incur charges.

## Running

```bash
.venvs/demo/bin/python cookbook/07_knowledge/02_building_blocks/01_chunking_strategies.py
```

## Further Reading

- [Knowledge Overview](https://docs.agno.com/knowledge/overview)
- [Chunking Strategies](https://docs.agno.com/knowledge/concepts/chunking/overview)
- [Embedders](https://docs.agno.com/knowledge/concepts/embedder/overview)
- [Vector Databases](https://docs.agno.com/knowledge/concepts/vector-db)
