# Building Blocks

Start with the bundled coffee guide. Inspect the passages, then choose a search or ranking technique to try with your own data.

## Start with chunking

```bash
.venv/bin/python cookbook/11_knowledge/02_building_blocks/chunking_strategies.py
.venv/bin/python cookbook/11_knowledge/02_building_blocks/chunking_strategies.py --size 150
```

The default run compares three strategies on the [coffee guide](../testing_resources/coffee.md)
with no database or model calls. Compare the first and last words of each preview. The default target is 300 characters. Try 150 or 600 to move the boundaries. The agentic splitter uses the same character limit. Semantic and Markdown modes use their own settings.

Use `--markdown` with `unstructured` and `markdown`,
`--semantic` with `chonkie[semantic]` and `numpy`, or `--agentic` to ask a model
where to split. The last two options use OpenAI.

## Trace CSV records to their source

Install `aiofiles` and read the sample menu. The latte description contains a comma and a newline in one quoted field. Look for two records with logical row numbers 2 and 3. The header stays out of the results.

```bash
.venv/bin/python cookbook/11_knowledge/02_building_blocks/csv_rows.py
```

## Inspect the source of Workflow.run

[code_chunking.py](code_chunking.py) reads the installed Python method and uses Chonkie to split it at syntax boundaries. The first run can download a set of Tree-sitter grammars, even when you specify Python. Use a prepared cache for offline work. These commands use the versions tested with Agno's code chunker.

```bash
uv pip install 'chonkie[code]==1.7.0' 'tree-sitter-language-pack==1.14.3'
python cookbook/11_knowledge/02_building_blocks/code_chunking.py
python cookbook/11_knowledge/02_building_blocks/code_chunking.py --lines
```

Compare the previews from a 500-character target and a custom tokenizer with a 20-line target. Large expressions can span chunks. This example needs no API key or database.

## Choose a search or ranking technique

Set `OPENAI_API_KEY` and install `openai` for embeddings or generation.
Provider calls may incur charges. Use development databases.

| Examples | Additional setup |
| --- | --- |
| Hybrid search, reranking, agentic filtering, embedders and MMR in memory | Install `qdrant-client`. Each script uses Qdrant in memory. A local payload-index warning is expected. |
| Hybrid search | Install `fastembed`. The first keyword or hybrid run downloads the sparse embedding model. |
| Manual and automatic reranking | Install `cohere` and set `COHERE_API_KEY`. |
| Filtering, PgVector MMR, recency, HyDE and PDF chunking | Start `./cookbook/scripts/run_pgvector.sh` and install `pgvector`, `sqlalchemy` and `psycopg[binary]`. |
| Embedders | Install `ollama`, start Ollama and run `ollama pull nomic-embed-text`. |
| Elasticsearch MMR | Start `./cookbook/scripts/run_elasticsearch.sh` and install `elasticsearch`. |

## Search a development table

Use the local PgVector setup above on port 5532. These four scripts print a fresh table name and remove that table on exit. Set `OPENAI_API_KEY` first. Embeddings, model calls and HyDE rewrites can incur charges.

```bash
python cookbook/11_knowledge/02_building_blocks/filtering.py
python cookbook/11_knowledge/02_building_blocks/hyde_query_transformer.py
python cookbook/11_knowledge/02_building_blocks/hyde_with_hybrid_search.py
```

In [filtering.py](filtering.py), compare Thai recipes with dishes rated above 2. Only green curry passes the difficulty test. The agent receives dessert matches only. In [hyde_query_transformer.py](hyde_query_transformer.py), compare the ranking with and without HyDE. In [hyde_with_hybrid_search.py](hyde_with_hybrid_search.py), look for the question and generated passage in the hybrid search text. Both vector and keyword search receive that text. A ranking can stay the same on three notes.

For [pdf_chunking.py](pdf_chunking.py), install `pypdf` and supply a local recipe PDF with selectable text. Only use material you can send to OpenAI. Each run indexes the PDF from scratch. The agentic option also asks the model for split positions.

```bash
python cookbook/11_knowledge/02_building_blocks/pdf_chunking.py recipes.pdf --strategy fixed
python cookbook/11_knowledge/02_building_blocks/pdf_chunking.py recipes.pdf --strategy document
python cookbook/11_knowledge/02_building_blocks/pdf_chunking.py recipes.pdf --strategy recursive
python cookbook/11_knowledge/02_building_blocks/pdf_chunking.py recipes.pdf --strategy agentic
```

Compare the printed chunk counts and answers for the same file. The reader joins pages before splitting.

## Examples

| File | What It Shows |
|------|---------------|
| [chunking_strategies.py](./chunking_strategies.py) | Compare the first three chunks from each strategy |
| [hybrid_search.py](./hybrid_search.py) | Vector, keyword, and hybrid search side by side |
| [reranking.py](./reranking.py) | Inspect search order before and after a manual Cohere pass |
| [filtering.py](./filtering.py) | Apply dictionary and expression filters in PgVector |
| [agentic_filtering.py](./agentic_filtering.py) | Agent-driven dynamic filter selection |
| [embedders.py](./embedders.py) | Comparing OpenAI and Ollama embedders |
| [knowledge_level_reranking.py](./knowledge_level_reranking.py) | Widen the candidate pool and rerank automatically on Knowledge |
| [mmr_diverse_results.py](./mmr_diverse_results.py) | Diversifying results with maximal marginal relevance |
| [mmr_with_pgvector.py](./mmr_with_pgvector.py) | Diversifying PgVector results |
| [mmr_with_elasticsearch.py](./mmr_with_elasticsearch.py) | Diversifying Elasticsearch results |
| [recency_boost.py](./recency_boost.py) | How a revised expense policy moves up the results |
| [hyde_query_transformer.py](./hyde_query_transformer.py) | Comparing a question with a hypothetical answer as a query |
| [hyde_with_hybrid_search.py](./hyde_with_hybrid_search.py) | Keeping the original question in hybrid search |
| [csv_rows.py](./csv_rows.py) | Keep quoted fields together and skip the header |
| [code_chunking.py](code_chunking.py) | Split Python source by syntax using two tokenizers |
| [pdf_chunking.py](pdf_chunking.py) | Search one recipe PDF with four chunking strategies |

Compare [manual reranking](reranking.py) with [automatic reranking](knowledge_level_reranking.py). With automatic reranking, two requested
results and a multiplier of three let the reranker consider up to six candidates.
In the three MMR examples, compare which duplicate suggestions disappear under maximal marginal
relevance. The ranking depends on the embeddings.

The [filtering example](filtering.py) uses PgVector because it supports filter expressions. The Qdrant
adapter accepts dictionary filters and ignores expression lists. In [agentic filtering](agentic_filtering.py), the
in-memory catalog exposes the `course` and `cuisine` metadata keys to the agent.

Server-backed examples create a fresh table or index and attempt to remove it
after each run. The database and schema persist.

## Separate draft and published policies

Install `qdrant-client` and `openai` and set `OPENAI_API_KEY`. [metadata_filters.py](metadata_filters.py) stores the sample policies in memory. It sends their text and the question to OpenAI for embeddings, which can incur charges.

```bash
.venv/bin/python cookbook/11_knowledge/02_building_blocks/metadata_filters.py
```

The first search can return both policies. Filtering for `published` should show two weeks. Switching to `draft` should show four weeks.

## Further reading

- [Knowledge Overview](https://docs.agno.com/knowledge/overview)
- [Chunking Strategies](https://docs.agno.com/knowledge/concepts/chunking/overview)
- [Embedders](https://docs.agno.com/knowledge/concepts/embedder/overview)
- [Vector Databases](https://docs.agno.com/knowledge/concepts/vector-db)
