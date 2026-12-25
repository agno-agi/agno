# Integrations

Choose a reader, embedding model, cloud storage service or vector database.

## Prerequisites

1. For examples using a local Qdrant server, run `./cookbook/scripts/run_qdrant.sh`.
2. Set `OPENAI_API_KEY` for examples using OpenAI.
3. Review [cloud access and embedding costs](cloud/README.md) before indexing remote files.
4. Install the provider packages listed for each managed database.

## Embedding models

[Compare embedding models](embedders/README.md) using one sentence. Try a local model, compare document and query modes, or search an in-memory collection.

## Readers

See the [reader setup](readers/README.md). The two local examples need no API key.

| File | Formats |
|------|---------|
| [readers/01_documents.py](./readers/01_documents.py) | Local PDF and Excel |
| [readers/02_data.py](./readers/02_data.py) | CSV, JSON |
| [readers/03_web.py](./readers/03_web.py) | Web page and remote PDF |
| [Docling](readers/docling/README.md) | Office documents, images, audio, markup and PDF exports |

## Cloud Storage

| File | Provider |
|------|----------|
| [cloud/01_aws.py](./cloud/01_aws.py) | S3 buckets |
| [cloud/02_azure.py](./cloud/02_azure.py) | Azure Blob Storage |
| [cloud/02_azure_sas.py](./cloud/02_azure_sas.py) | Azure Blob Storage with SAS |
| [cloud/03_gcp.py](./cloud/03_gcp.py) | Google Cloud Storage |
| [cloud/04_sharepoint.py](./cloud/04_sharepoint.py) | SharePoint |
| [cloud/05_github_dynamic_repo.py](./cloud/05_github_dynamic_repo.py) | Two public GitHub repositories |
| [cloud/06_multi_source.py](./cloud/06_multi_source.py) | GitHub and S3 |

## Retrieval integrations

See [RAG integrations](rag/README.md) for Infinity, LightRAG and LangChain examples.

## Vector databases

See [setup and storage details](vector_dbs/README.md) before starting a server.


| File | Databases |
|------|-----------|
| [vector_dbs/01_qdrant.py](./vector_dbs/01_qdrant.py) | Qdrant vector and hybrid search |
| [vector_dbs/02_local.py](./vector_dbs/02_local.py) | ChromaDB + LanceDB (local development) |
| [vector_dbs/03_managed.py](./vector_dbs/03_managed.py) | Pinecone namespaces |
| [vector_dbs/04_pgvector.py](./vector_dbs/04_pgvector.py) | PgVector (PostgreSQL) |
| [vector_dbs/05_scylladb.py](./vector_dbs/05_scylladb.py) | ScyllaDB |
| [vector_dbs/06_local_agent.py](./vector_dbs/06_local_agent.py) | Chroma, LanceDB or Qdrant search with an agent |
| [vector_dbs/07_remove_vectors.py](./vector_dbs/07_remove_vectors.py) | Keep the catalog while removing draft vectors |
| [vector_dbs/08_pgvector_search.py](./vector_dbs/08_pgvector_search.py) | PgVector sync, async and weighted hybrid search |
| [vector_dbs/09_pgvector_history.py](./vector_dbs/09_pgvector_history.py) | PgVector retrieval and PostgreSQL session history |
| [vector_dbs/10_langchain_retriever.py](./vector_dbs/10_langchain_retriever.py) | LangChain and Chroma |
| [vector_dbs/11_llamaindex_retriever.py](./vector_dbs/11_llamaindex_retriever.py) | LlamaIndex in-memory retrieval |
| [vector_dbs/12_surrealdb.py](./vector_dbs/12_surrealdb.py) | In-memory SurrealDB search with sync and async clients |
| [vector_dbs/13_milvus.py](./vector_dbs/13_milvus.py) | Milvus Lite dense and hybrid recipe search |
| [vector_dbs/14_upstash.py](./vector_dbs/14_upstash.py) | Upstash hosted or OpenAI embeddings in a new namespace |
| [vector_dbs/15_redis.py](./vector_dbs/15_redis.py) | Redis vector or hybrid search and removal by name |
| [vector_dbs/16_valkey.py](./vector_dbs/16_valkey.py) | Valkey nearest-neighbor search with GLIDE |
| [vector_dbs/17_lightrag.py](./vector_dbs/17_lightrag.py) | LightRAG references and optional document uploads |
| [vector_dbs/18_clickhouse.py](./vector_dbs/18_clickhouse.py) | ClickHouse L2 search with optional SQLite history |
| [vector_dbs/19_mongodb.py](./vector_dbs/19_mongodb.py) | Atlas vector search, async retrieval and hybrid ranking |
| [vector_dbs/20_weaviate.py](./vector_dbs/20_weaviate.py) | Weaviate vector search and adjustable hybrid scoring |
| [vector_dbs/21_singlestore.py](./vector_dbs/21_singlestore.py) | SingleStore dot product search and deletion by name |
| [vector_dbs/22_pinecone.py](./vector_dbs/22_pinecone.py) | Pinecone dense and hybrid queries in a new namespace |
| [Elasticsearch](vector_dbs/elasticsearch/README.md) | Vector, async and hybrid recipe search |

## Running

```bash
.venvs/demo/bin/python cookbook/11_knowledge/05_integrations/readers/01_documents.py
```

## Further Reading

- [Knowledge Overview](https://docs.agno.com/knowledge/overview)
- [Readers](https://docs.agno.com/knowledge/concepts/readers/overview)
- [Vector Databases](https://docs.agno.com/knowledge/concepts/vector-db)
