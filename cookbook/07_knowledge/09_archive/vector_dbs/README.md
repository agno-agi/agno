# Archived vector database examples

These examples illustrate backend-specific behavior. For a comparison across
backends, see [per-user isolation](../../04_advanced/07_per_user_isolation/).
Use development services and check each archived script's storage settings.

## Try an example

Run from the repository root after installing the packages listed in the script.

```bash
.venv/bin/python cookbook/07_knowledge/09_archive/vector_dbs/qdrant_db_offline_mode.py
```

| Example | What to expect |
| --- | --- |
| [Qdrant offline](./qdrant_db_offline_mode.py) | Download the embedding models first, then disconnect when prompted. Documents stay in memory. Model caches remain on disk. Start Ollama and pull `llama3.2` before running. |
| [Chroma batch size](./chroma_db_batch_size_limit.py) | Install `chromadb` and set `OPENAI_API_KEY`. The script prints the stored chunk count. About 6,000 chunks go to the OpenAI embedder, which can incur charges. Documents stay in memory. |
| [Couchbase](./couchbase_db.py) | Use a development cluster with Search enabled and the `recipe_bucket` bucket. Each sync, async and batch run creates a fresh collection and search index and attempts to remove both afterward. OpenAI calls can incur charges. |
| [Weaviate upsert](./weaviate_db_upsert.py) | Install `weaviate-client` and `sentence-transformers`, then start `./cookbook/scripts/run_weaviate.sh`. The script inserts the same PDF twice with duplicate detection on the second insert. It attempts to remove its temporary collection afterward. |
