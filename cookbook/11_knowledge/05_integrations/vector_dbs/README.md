# Vector databases

Set `OPENAI_API_KEY` for embeddings. Examples 03, 05 and the Elasticsearch
scripts also use an OpenAI agent. These calls can incur charges. Use development
services and install the packages listed for the script you choose.

## Try embedded search

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/02_local.py
```

With `chromadb`, `lancedb`, `pyarrow` and `openai` installed, compare the top
passages returned by Chroma vector search and LanceDB hybrid search for the
same question. Look for the French press passage about a plunger. Chroma
runs in memory and LanceDB uses a temporary directory.

## Try a server

| Script | Setup and behavior |
| --- | --- |
| [Qdrant](01_qdrant.py) | Start `./cookbook/scripts/run_qdrant.sh`. Install `qdrant-client`, `fastembed` and `cohere`. The first hybrid search downloads a sparse model. |
| [Pinecone](03_managed.py) | Install `pinecone` and set `PINECONE_API_KEY`. Uses a fresh namespace in `knowledge-demo`. The script can create a 1,536-dimension serverless index in AWS us-east-1. This index persists and can incur charges. |
| [PgVector](04_pgvector.py) | Start `./cookbook/scripts/run_pgvector.sh`. Install `pgvector`, `sqlalchemy`, `psycopg[binary]` and `cohere`. |
| [ScyllaDB](05_scylladb.py) | Use a local node on port 9042 with vector search and CassIO compatibility enabled. Install `scylla-driver` and `cassio`. The `agno_knowledge` keyspace persists. |
| [Elasticsearch](elasticsearch/README.md) | Try vector, asynchronous and hybrid search against a disposable local index. |

Set `COHERE_API_KEY` for the Qdrant and PgVector comparisons. Each prints
results for the same question using vector search, then hybrid search with
reranking. The order may be identical for this small sample.

The server examples attempt to remove just their generated collection,
namespace or table after the demo. A failed setup or cleanup can leave data behind.
