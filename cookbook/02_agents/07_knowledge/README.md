# Agent knowledge

Examples for retrieval-augmented generation, knowledge filters, and custom retrievers.

## Files
- `agentic_rag.py` - Agentic RAG with PgVector.
- `agentic_rag_with_reasoning.py` - Agentic RAG with reasoning tools.
- `agentic_rag_with_reranking.py` - Agentic RAG with Cohere reranking.
- `custom_retriever.py` - Use a custom retrieval function instead of a Knowledge instance.
- `knowledge_filters.py` - Filter knowledge searches with static or agentic filters.
- [rag_custom_embeddings.py](rag_custom_embeddings.py) - Compare multilingual notes using local embeddings and reranking.
- `references_format.py` - Control reference format (JSON vs YAML).
- `traditional_rag.py` - Traditional RAG with context injection.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- For examples using PgVector, start PostgreSQL with `./cookbook/scripts/run_pgvector.sh`.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/07_knowledge/<file>.py`

## Try multilingual retrieval

Set `OPENAI_API_KEY` for the paid answer. Sentence Transformers downloads the multilingual MiniLM embedder and BAAI reranker on first use. The models remain in your local cache and can require several gigabytes of storage and memory. Each run builds a temporary LanceDB table and removes it on exit.

```bash
uv pip install --python .venvs/demo/bin/python lancedb pyarrow sentence-transformers numpy openai
.venvs/demo/bin/python cookbook/02_agents/07_knowledge/rag_custom_embeddings.py
```

The agent searches ten notes across five languages. Look for quotes mentioning aloe vera and chamomile. Change the question to ask which makeup trends recur across languages. Give each new note a distinct name so indexing it keeps the other notes.
