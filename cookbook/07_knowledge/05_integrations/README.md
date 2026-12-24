# Integrations

Specific reader, cloud storage, and vector database integrations.

## Prerequisites

1. For examples using a local Qdrant server, run `./cookbook/scripts/run_qdrant.sh`.
2. Set `OPENAI_API_KEY` for examples using OpenAI.
3. For cloud: set provider-specific credentials (see each file)
4. For managed DBs: install provider packages (see each file)

## Readers

| File | Formats |
|------|---------|
| [readers/01_documents.py](./readers/01_documents.py) | PDF, DOCX, PPTX, Excel |
| [readers/02_data.py](./readers/02_data.py) | CSV, JSON |
| [readers/03_web.py](./readers/03_web.py) | Website, YouTube, ArXiv, Firecrawl |

## Cloud Storage

| File | Provider |
|------|----------|
| [cloud/01_aws.py](./cloud/01_aws.py) | S3 buckets |
| [cloud/02_azure.py](./cloud/02_azure.py) | Azure Blob Storage |
| [cloud/03_gcp.py](./cloud/03_gcp.py) | Google Cloud Storage |
| [cloud/04_sharepoint.py](./cloud/04_sharepoint.py) | SharePoint |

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

## Running

```bash
.venvs/demo/bin/python cookbook/07_knowledge/05_integrations/readers/01_documents.py
```

## Further Reading

- [Knowledge Overview](https://docs.agno.com/knowledge/overview)
- [Readers](https://docs.agno.com/knowledge/concepts/readers/overview)
- [Vector Databases](https://docs.agno.com/knowledge/concepts/vector-db)
