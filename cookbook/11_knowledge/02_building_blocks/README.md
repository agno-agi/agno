# Building Blocks

Core components you can configure to customize knowledge behavior.

## Start with chunking

```bash
.venv/bin/python cookbook/11_knowledge/02_building_blocks/01_chunking_strategies.py
.venv/bin/python cookbook/11_knowledge/02_building_blocks/01_chunking_strategies.py --size 150
```

The default run compares three strategies on the [coffee guide](../testing_resources/coffee.md)
with no database or model calls. Compare the first and last words of each preview. The default target is 300 characters. Try 150 or 600 to move the boundaries. The agentic splitter uses the same character limit. Semantic and Markdown modes use their own settings.

Use `--markdown` with `unstructured` and `markdown`,
`--semantic` with `chonkie[semantic]` and `numpy`, or `--agentic` to ask a model
where to split. The last two options use OpenAI.

## Trace CSV records to their source

Install `aiofiles` and read the sample menu. The latte description contains a comma and a newline in one quoted field. Look for two records with logical row numbers 2 and 3. The header stays out of the results.

```bash
.venv/bin/python cookbook/11_knowledge/02_building_blocks/14_csv_rows.py
```

## Setup for the other examples

Set `OPENAI_API_KEY` and install `openai` for embeddings or generation.
Provider calls may incur charges. Use development databases.

| Examples | Additional setup |
| --- | --- |
| 02, 03, 05–08 | Install `qdrant-client`. Each script uses Qdrant in memory. A local payload-index warning is expected. |
| 02 | Install `fastembed`. The first keyword or hybrid run downloads the sparse embedding model. |
| 03, 07 | Install `cohere` and set `COHERE_API_KEY`. |
| 04, 09, 11–13 | Start `./cookbook/scripts/run_pgvector.sh` and install `pgvector`, `sqlalchemy` and `psycopg[binary]`. |
| 06 | Install `ollama`, start Ollama and run `ollama pull nomic-embed-text`. |
| 10 | Start `./cookbook/scripts/run_elasticsearch.sh` and install `elasticsearch`. |

## Examples

| File | What It Shows |
|------|---------------|
| [01_chunking_strategies.py](./01_chunking_strategies.py) | Compare the first three chunks from each strategy |
| [02_hybrid_search.py](./02_hybrid_search.py) | Vector, keyword, and hybrid search side by side |
| [03_reranking.py](./03_reranking.py) | Inspect search order before and after a manual Cohere pass |
| [04_filtering.py](./04_filtering.py) | Apply dictionary and expression filters in PgVector |
| [05_agentic_filtering.py](./05_agentic_filtering.py) | Agent-driven dynamic filter selection |
| [06_embedders.py](./06_embedders.py) | Comparing OpenAI and Ollama embedders |
| [07_knowledge_level_reranking.py](./07_knowledge_level_reranking.py) | Widen the candidate pool and rerank automatically on Knowledge |
| [08_mmr_diverse_results.py](./08_mmr_diverse_results.py) | Diversifying results with maximal marginal relevance |
| [09_mmr_with_pgvector.py](./09_mmr_with_pgvector.py) | Diversifying PgVector results |
| [10_mmr_with_elasticsearch.py](./10_mmr_with_elasticsearch.py) | Diversifying Elasticsearch results |
| [11_recency_boost.py](./11_recency_boost.py) | How a revised expense policy moves up the results |
| [12_hyde_query_transformer.py](./12_hyde_query_transformer.py) | Comparing a question with a hypothetical answer as a query |
| [13_hyde_with_hybrid_search.py](./13_hyde_with_hybrid_search.py) | Keeping the original question in hybrid search |
| [14_csv_rows.py](./14_csv_rows.py) | Keep quoted fields together and skip the header |

Compare 03 and 07 to see where reranking runs. In 07, two requested
results and a multiplier of three let the reranker consider up to six candidates.
In 08–10, compare which duplicate suggestions disappear under maximal marginal
relevance. The ranking depends on the embeddings.

Example 04 uses PgVector because it supports filter expressions. The Qdrant
adapter accepts dictionary filters and ignores expression lists. In 05, the
in-memory catalog exposes the `course` and `cuisine` metadata keys to the agent.

Server-backed examples create a fresh table or index and attempt to remove it
after each run. The database and schema persist.

## Further Reading

- [Knowledge Overview](https://docs.agno.com/knowledge/overview)
- [Chunking Strategies](https://docs.agno.com/knowledge/concepts/chunking/overview)
- [Embedders](https://docs.agno.com/knowledge/concepts/embedder/overview)
- [Vector Databases](https://docs.agno.com/knowledge/concepts/vector-db)
