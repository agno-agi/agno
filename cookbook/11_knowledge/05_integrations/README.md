# Integrations

Choose a reader, embedding model, cloud storage service or vector database.

## Preview two local files

Install `pypdf` and `openpyxl` alongside Agno. Run this from the repository root.

```bash
.venvs/demo/bin/python cookbook/11_knowledge/05_integrations/readers/read_documents.py
```

Look for Jordan Mitchell in the PDF and product rows from the spreadsheet.
These previews stay local. You can inspect the inputs before choosing a provider.

## Before indexing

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
| [readers/read_documents.py](./readers/read_documents.py) | Local PDF and Excel |
| [readers/read_structured_data.py](./readers/read_structured_data.py) | CSV, JSON |
| [readers/read_web_sources.py](./readers/read_web_sources.py) | Web page and remote PDF |
| [Docling](readers/docling/README.md) | Office documents, images, audio, markup and PDF exports |

## Cloud Storage

| File | Provider |
|------|----------|
| [cloud/aws_s3.py](./cloud/aws_s3.py) | S3 buckets |
| [cloud/azure_blob.py](./cloud/azure_blob.py) | Azure Blob Storage |
| [cloud/azure_sas.py](./cloud/azure_sas.py) | Azure Blob Storage with SAS |
| [cloud/google_cloud_storage.py](./cloud/google_cloud_storage.py) | Google Cloud Storage |
| [cloud/sharepoint_files.py](./cloud/sharepoint_files.py) | SharePoint |
| [cloud/github_repository.py](./cloud/github_repository.py) | Two public GitHub repositories |
| [cloud/multi_source.py](./cloud/multi_source.py) | GitHub and S3 |

## Retrieval integrations

See [RAG integrations](rag/README.md) for Infinity, LightRAG and LangChain examples.

## Vector databases

See [setup and storage details](vector_dbs/README.md) before starting a server.


| File | Databases |
|------|-----------|
| [vector_dbs/qdrant_comparison.py](./vector_dbs/qdrant_comparison.py) | Qdrant vector and hybrid search |
| [vector_dbs/local_stores.py](./vector_dbs/local_stores.py) | ChromaDB + LanceDB (local development) |
| [vector_dbs/managed_stores.py](./vector_dbs/managed_stores.py) | Pinecone namespaces |
| [vector_dbs/pgvector_comparison.py](./vector_dbs/pgvector_comparison.py) | PgVector (PostgreSQL) |
| [vector_dbs/scylladb_search.py](./vector_dbs/scylladb_search.py) | ScyllaDB |
| [vector_dbs/local_agent.py](./vector_dbs/local_agent.py) | Chroma, LanceDB or Qdrant search with an agent |
| [vector_dbs/remove_vectors.py](./vector_dbs/remove_vectors.py) | Keep the catalog while removing draft vectors |
| [vector_dbs/pgvector_search.py](./vector_dbs/pgvector_search.py) | PgVector sync, async and weighted hybrid search |
| [vector_dbs/pgvector_history.py](./vector_dbs/pgvector_history.py) | PgVector retrieval and PostgreSQL session history |
| [vector_dbs/langchain_retriever.py](./vector_dbs/langchain_retriever.py) | LangChain and Chroma |
| [vector_dbs/llamaindex_retriever.py](./vector_dbs/llamaindex_retriever.py) | LlamaIndex in-memory retrieval |
| [vector_dbs/surrealdb_search.py](./vector_dbs/surrealdb_search.py) | In-memory SurrealDB search with sync and async clients |
| [vector_dbs/milvus_search.py](./vector_dbs/milvus_search.py) | Milvus Lite dense and hybrid recipe search |
| [vector_dbs/upstash_search.py](./vector_dbs/upstash_search.py) | Upstash hosted or OpenAI embeddings in a new namespace |
| [vector_dbs/redis_search.py](./vector_dbs/redis_search.py) | Redis vector or hybrid search and removal by name |
| [vector_dbs/valkey_search.py](./vector_dbs/valkey_search.py) | Valkey nearest-neighbor search with GLIDE |
| [vector_dbs/lightrag_search.py](./vector_dbs/lightrag_search.py) | LightRAG references and optional document uploads |
| [vector_dbs/clickhouse_search.py](./vector_dbs/clickhouse_search.py) | ClickHouse L2 search with optional SQLite history |
| [vector_dbs/mongodb_search.py](./vector_dbs/mongodb_search.py) | Atlas vector search, async retrieval and hybrid ranking |
| [vector_dbs/weaviate_search.py](./vector_dbs/weaviate_search.py) | Weaviate vector search and adjustable hybrid scoring |
| [vector_dbs/singlestore_search.py](./vector_dbs/singlestore_search.py) | SingleStore dot product search and deletion by name |
| [vector_dbs/pinecone_search.py](./vector_dbs/pinecone_search.py) | Pinecone dense and hybrid queries in a new namespace |
| [Cassandra](vector_dbs/cassandra_search.py) | Search recipes in a temporary keyspace |
| [Couchbase](vector_dbs/couchbase_search.py) | Query a temporary scope with a search index |
| [Cosmos DB](vector_dbs/cosmos_mongodb_search.py) | Read an existing MongoDB vCore vector index |
| [Elasticsearch](vector_dbs/elasticsearch/README.md) | Vector, async and hybrid recipe search |

## Further Reading

- [Knowledge Overview](https://docs.agno.com/knowledge/overview)
- [Readers](https://docs.agno.com/knowledge/concepts/readers/overview)
- [Vector Databases](https://docs.agno.com/knowledge/concepts/vector-db)
