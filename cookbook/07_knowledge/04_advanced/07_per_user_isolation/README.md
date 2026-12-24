# Per-user retrieval

Alice and Bob each save a private visit date. A third note about the depot entrance has no owner, so both can find it. Try the same question through Alice's agent and inspect the sources it retrieved.

## Start with a local index

Run `./scripts/demo_setup.sh` from the repository root and set `OPENAI_API_KEY`. The sample notes and questions go to OpenAI for embeddings and an answer. These requests can incur charges.

```bash
uv pip install --python .venvs/demo/bin/python openai chromadb
.venvs/demo/bin/python cookbook/07_knowledge/04_advanced/07_per_user_isolation/chroma_db.py
```

Check the search results before reading the answer.

| Caller | Expected notes |
| --- | --- |
| Alice | Tuesday visit and west entrance |
| Bob | Thursday visit and west entrance |
| Unscoped | Both visits and the west entrance |

The script checks each set of notes against the table above, then checks every source returned to Alice's agent. The agent should know the entrance and have no source for Bob's visit. Change the question to ask about Alice's visit and look for Tuesday.

**Use a trusted user ID.** A write without `user_id` creates shared data. A search without `user_id` can return every owner's data. In an application, reject missing identities before calling search. The unscoped search here demonstrates the difference on fictional data.

## Choose a backend

Each file is standalone. Install the package for your backend in the same environment as OpenAI and run the corresponding file from the repository root. Start with [Chroma](chroma_db.py) or [Qdrant](qdrant_db.py) in memory, or [LanceDB](lance_db.py) in a temporary directory.

```bash
uv pip install --python .venvs/demo/bin/python qdrant-client lancedb pyarrow
.venvs/demo/bin/python cookbook/07_knowledge/04_advanced/07_per_user_isolation/qdrant_db.py
.venvs/demo/bin/python cookbook/07_knowledge/04_advanced/07_per_user_isolation/lance_db.py
```

Chroma uses a separate collection per owner and a base collection for shared notes. LanceDB filters the owner column before ranking. Qdrant checks the owner in each point's payload. It can warn that payload indexes have no effect in local mode. The ownership filter still applies. To try a Qdrant server, replace `location=":memory:"` with `location="http://localhost:6333"`.

### Server backends

Use a disposable development database. The file prints a unique storage name and attempts to remove only that run's data on exit. Parent databases, schemas, keyspaces, buckets and scopes can remain. Check the printed name after an interrupted run. Several stores update their search indexes asynchronously. If the result count is incomplete, check the ingestion log and index readiness.

For PostgreSQL with pgvector, start a development instance on port 5532 with the settings in [run_pgvector.sh](../../../scripts/run_pgvector.sh).

```bash
uv pip install --python .venvs/demo/bin/python "psycopg[binary]" pgvector sqlalchemy
.venvs/demo/bin/python cookbook/07_knowledge/04_advanced/07_per_user_isolation/pgvector_db.py
```

| Example | Python packages | Setup and ownership |
| --- | --- | --- |
| [PgVector](pgvector_db.py) | `pgvector` `psycopg[binary]` `sqlalchemy` | A nullable column holds the owner. The shared row has a null owner. |
| [Cassandra](cassandra_db.py) | `cassandra-driver` `cassio` | Port 9042. The example creates the `per_user_demo` keyspace if needed and uses 1,024-dimensional embeddings. |
| [ClickHouse](clickhouse_db.py) | `clickhouse-connect` | Port 8123, database `ai`. The adapter uses an empty owner string for shared chunks. |
| [Couchbase](couchbase_db.py) | `couchbase` | Enable Search and create the `per_user_demo` bucket. The script defines a keyword index on `user_id`. Set `COUCHBASE_CONNECTION_STRING`, `COUCHBASE_USER` and `COUCHBASE_PASSWORD` to override the local defaults. |
| [Elasticsearch](elasticsearch_db.py) | `elasticsearch[async]` | Port 9200. A keyword filter selects the owner and unowned chunks during nearest-neighbor search. |
| [Milvus](milvus_db.py) | `pymilvus` | Run a standalone server on port 19530. This example needs scalar fields on retrieval, which Milvus Lite can omit. |
| [MongoDB](mongo_db.py) | `pymongo` | Use Atlas Local with `$vectorSearch` on port 27017. The vector query filters on the top-level owner field. |
| [OpenSearch](opensearch_db.py) | `opensearch-py` `aiohttp` | Port 9200. The filter accepts the user's keyword or an absent owner. Stop Elasticsearch first if it uses this port. |
| [Redis](redis_db.py) | `redis` `redisvl` | Redis Stack on port 6379. A tag marks each owner or shared chunk. |
| [SingleStore](singlestore_db.py) | `sqlalchemy` `pymysql` | Set `SINGLESTORE_DATABASE`, `SINGLESTORE_USERNAME`, `SINGLESTORE_PASSWORD`, `SINGLESTORE_HOST` and `SINGLESTORE_PORT`. Choose a disposable schema. |
| [SurrealDB](surreal_db.py) | `surrealdb` | Port 8000. Both clients use the `agno` namespace and `demo` database. The search binds the user ID separately from other variables. |
| [Valkey](valkey_db.py) | `valkey-glide-sync` | Use Valkey Bundle with search enabled on port 6379. Stop Redis first if it uses this port. |
| [Weaviate](weaviate_db.py) | `weaviate-client` | Use a local instance. Scoped searches include chunks whose owner property is unset. |

### Managed services

Use development credentials. Your provider may charge for storage and requests.

- [Pinecone](pinecone_db.py) requires `pinecone` and `PINECONE_API_KEY`. It can create the `per-user-isolation-demo` serverless index in AWS `us-east-1`. The index persists and can incur charges. Only the temporary namespace is cleared.
- [Upstash](upstash_db.py) requires `upstash-vector`, `UPSTASH_VECTOR_REST_URL` and `UPSTASH_VECTOR_REST_TOKEN`. Use an existing index with 1,536 dimensions. Cleanup drops only the temporary namespace.
