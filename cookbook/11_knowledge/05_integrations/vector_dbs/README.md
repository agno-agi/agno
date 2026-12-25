# Vector databases

Set `OPENAI_API_KEY` for embeddings or the agent model. These calls can incur
charges. Use development services and install the packages listed for the
script you choose.

## Try embedded search

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/02_local.py
```

With `chromadb`, `lancedb`, `pyarrow` and `openai` installed, compare the top
passages returned by Chroma vector search and LanceDB hybrid search for the
same question. Look for the French press passage about a plunger. Chroma
runs in memory and LanceDB uses a temporary directory.

## Ask an agent to find a recipe

[Search a local index](06_local_agent.py) uses two sample notes. Choose one
store and install its packages alongside `openai` in the Agno environment.

| Store | Packages | Local index |
| --- | --- | --- |
| `chroma` (default) | `chromadb` | Temporary directory |
| `lancedb` | `lancedb pyarrow` | Temporary directory |
| `qdrant` | `qdrant-client` | In memory, no server |

Run one command from the repository root.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/06_local_agent.py chroma
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/06_local_agent.py lancedb --hybrid
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/06_local_agent.py qdrant --async
```

Look for the search query, the Massaman curry source and an ingredient list.
The script stops if the agent returns no references. Use `--async` on any store
to await ingestion and the agent run. Qdrant needs its own in-memory collection
for the async client. The LanceDB adapter still performs synchronous table work.

Add `--hybrid` to combine vector search with a word filter in Chroma,
full-text search in LanceDB or sparse vectors in Qdrant. For Qdrant hybrid
search install `fastembed` and allow a sparse model download on first use.

To use a Thai cookbook that includes Massaman curry, install `pypdf` and add
`--pdf recipes.pdf`. Use a text PDF you can share with OpenAI. The index
is temporary, but the script sends text for embedding and retrieved passages
to the model.

## Remove draft recipes

[Remove vectors](07_remove_vectors.py) builds a fresh three-recipe index
and a temporary SQLite catalog. Install `sqlalchemy` alongside `openai` and
your chosen store's packages. This lesson calls only the embedding model.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/07_remove_vectors.py chroma
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/07_remove_vectors.py chroma --by-metadata
```

Substitute `lancedb` or `qdrant` for `chroma` to try another store. The first
command removes Draft curry by name. The second removes both drafts by edition.
Published curry stays searchable and the catalog keeps all three entries
until the temporary directory closes.

## Ask a PgVector agent

Use a disposable PostgreSQL server for examples 08 and 09. Install
`openai`, `pgvector`, `sqlalchemy` and `psycopg[binary]`. Start the server in a
separate terminal with port 5532 free. Wait until it accepts connections.
Stop it with Ctrl+C after the examples. This removes its temporary data.

```bash
docker run --rm --tmpfs /var/lib/postgresql:rw \
  -e POSTGRES_USER=ai -e POSTGRES_PASSWORD=ai -e POSTGRES_DB=ai \
  -p 127.0.0.1:5532:5432 agnohq/pgvector:18
```

Run [PgVector search](08_pgvector_search.py) from the repository root.
Start with the first command and choose a variation.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/08_pgvector_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/08_pgvector_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/08_pgvector_search.py --hybrid
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/08_pgvector_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/08_pgvector_search.py --remove-by metadata
```

Look for the search query and the ingredients for Massaman curry.
`--async` awaits ingestion and the agent call. Some database writes still
run synchronously. `--hybrid` combines 70% vector similarity with 30%
normalized PostgreSQL text rank.

The sample includes a curry recipe and a tea recipe. Name removal leaves
the tea. Metadata removal matches both Thai recipes and leaves zero rows.
To replace the curry note, install `pypdf` and add `--pdf recipes.pdf` with
a text PDF containing a Massaman curry recipe. Use a file you can share
with OpenAI.

[Recall the first question](09_pgvector_history.py) uses the same PostgreSQL
server for hybrid retrieval and two agent runs. Look for a recipe answer,
then the earlier question from the `soup` session.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/09_pgvector_history.py
```

Both examples create a separate vector table per run and try to remove
it on exit. A failed setup or cleanup can leave a table behind. On a
persistent server, the vector extension and schemas can remain. **Example
09 retains the conversation and run records** in the printed schema until
the disposable server stops. Use a dedicated development database.

## Query a retriever built outside Agno

Run one of the following commands after installing `openai` and its
additional packages. Both examples index the [included sample](../../testing_resources/state_of_the_union.txt)
and ask about the first radio and television broadcasts. Look for the
search query and the years 1923 and 1947. OpenAI receives the text and query.

| Example | Additional packages | What owns the index |
| --- | --- | --- |
| [LangChain](10_langchain_retriever.py) | `langchain-chroma`, `langchain-openai`, `langchain-text-splitters` | LangChain builds and reopens a temporary Chroma collection. |
| [LlamaIndex](11_llamaindex_retriever.py) | `llama-index-core`, `llama-index-embeddings-openai` | LlamaIndex splits a text file and builds an in-memory index. |

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/10_langchain_retriever.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/11_llamaindex_retriever.py
```

Both wrappers use synchronous retrieval even when you add `--async` to await
the agent. The wrapper can warn about an unsupported existence check.
The external library owns ingestion, filtering and access control.

With LangChain, try `--vectorstore` to let Agno create the retriever.
With LlamaIndex, use `--essay essay.txt` to ask about “low end eats the
high end” in a local UTF-8 essay you can share with OpenAI.

## Search two more local stores

Both scripts use the same Massaman curry note. Look for the query and
an ingredient list. Run one command from the repository root. Add
`--pdf recipes.pdf` with a text PDF containing the recipe to replace the
sample. Install `pypdf` for this option. Use a document you can send to OpenAI.

### SurrealDB

Install `surrealdb==2.0.0` and `openai`. [SurrealDB search](12_surrealdb.py)
creates an in-memory database. Both connections close after the run.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/12_surrealdb.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/12_surrealdb.py --async
```

The async path supplies a sync client for the initial schema check and
creates the index on the separate in-memory async client before ingestion.
Each run starts empty, so the example uses inserts with `upsert=False`.

### Milvus Lite

Use a separate Python 3.12 environment with Agno on a platform that
supports [Milvus Lite](https://milvus.io/docs/milvus_lite.md). The pins
below were checked on Apple silicon. Lite 2.5.1 still imports the deprecated
`pkg_resources` module. With Lite 3.0 and PyMilvus 3.0.1 the local adapter
returned hits with no recipe text in our checks.

```bash
uv pip install openai pymilvus==2.6.9 milvus-lite==2.5.1 setuptools==80.10.2
python cookbook/11_knowledge/05_integrations/vector_dbs/13_milvus.py
python cookbook/11_knowledge/05_integrations/vector_dbs/13_milvus.py --async --hybrid
python cookbook/11_knowledge/05_integrations/vector_dbs/13_milvus.py --remove
```

[Milvus Lite search](13_milvus.py) creates a temporary database and closes
its local server on exit. `--hybrid` combines dense embeddings with sparse
word matches. Indexing and search happen in the same process because the
adapter hashes words with Python's process-specific hash. `--remove`
removes the recipe by name and checks that the name is absent. Filtering
on metadata is unreliable with this schema because the adapter writes it
as a JSON string.

## Search an Upstash development index

[Upstash search](14_upstash.py) writes to a serverless index. Create a
development index with a hosted embedding model in the
[Upstash Console](https://console.upstash.com). Install `upstash-vector==0.8.0`
and `openai`. Set `UPSTASH_VECTOR_REST_URL`, `UPSTASH_VECTOR_REST_TOKEN`
and `OPENAI_API_KEY`. Both providers receive recipe text and can charge for use.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/14_upstash.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/14_upstash.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/14_upstash.py --remove-by metadata
```

Look for a generated namespace, query and ingredients. The script waits
for indexing and requests cleanup of only that namespace. An interruption
or failed cleanup can leave data there. The index persists.
`--remove-by name` and `--remove-by metadata` request filtered deletion
before namespace cleanup. A successful request does not verify a row count.

For OpenAI embeddings, use a separate 1,536-dimensional index without a
hosted model. Update the REST credentials and pass `--openai-embeddings`.
The async agent path still uses synchronous Upstash writes and search.
To use a local PDF you can share with both providers, install `pypdf`
and add `--pdf recipes.pdf`.

## Compare Redis and Valkey

[Redis](15_redis.py) and [Valkey](16_valkey.py) both search for the ingredients
of Massaman curry. Each run writes to a fresh index on `127.0.0.1:6379`.
Use one disposable server at a time. Start it in a separate terminal and
stop it with Ctrl+C after the example. Docker may download an image.

Each script prints the generated index name and attempts to remove that index
and its data on exit. An interruption or cleanup failure can leave data behind.
OpenAI receives the recipe, query and retrieved text. These calls can incur
charges. Install `openai` and the packages for the server you choose.

### Redis

Use Redis with Search. Hybrid mode needs Redis 8.4 or later. The examples
use `redis==7.4.1` and `redisvl==0.26.0`.

```bash
docker run --rm -p 127.0.0.1:6379:6379 redis:8.4
```

From the repository root in your other terminal, run one command.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/15_redis.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/15_redis.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/15_redis.py --hybrid
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/15_redis.py --remove
```

Look for the search query and ingredients. `--hybrid` combines keyword
and vector search. `--remove` first deletes the recipe by name and checks
for remaining matches. The adapter checks up to 1,000 chunks for this
deletion. Use a small input. A `doc_type` metadata value is not an indexed
tag in this schema. The async path uses asynchronous Redis writes and
runs synchronous search in a worker thread.

### Valkey

Use Valkey with the search module and install `valkey-glide-sync==2.5.1`.

```bash
docker run --rm -p 127.0.0.1:6379:6379 valkey/valkey-bundle
```

From the repository root in your other terminal, run one command.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/16_valkey.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/16_valkey.py --async
```

Look for the same ingredients returned by nearest-neighbor search. The
async path moves the synchronous GLIDE operations to worker threads.
For either server, install `pypdf` and add `--pdf recipes.pdf` to use a
small text PDF containing a Massaman curry recipe you can send to OpenAI.

## Inspect LightRAG references

[LightRAG](17_lightrag.py) queries an existing graph by default. Start a
dedicated development server on `http://localhost:9621` or set
`LIGHTRAG_SERVER_URL` to a trusted server. Set `LIGHTRAG_API_KEY` for
servers that require it. The server and its model providers can retain
content and charge for processing. Agno sends retrieved answers and
references to OpenAI. The wrapper does not enforce filters or per-user
isolation.

Install `openai` and `httpx`. With an indexed graph, replace the question
below with one your documents can answer.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/17_lightrag.py --question "What skills does Jordan Mitchell have?"
```

To start with the [sample CV](../../testing_resources/cv_1.pdf), use
the following command once. This **uploads the file**. LightRAG keeps it
until you remove it on the server. Check the returned document ID on the
server and wait for indexing before asking a question.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/17_lightrag.py --upload-pdf cookbook/11_knowledge/testing_resources/cv_1.pdf
```

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/17_lightrag.py --async
```

Look for the answer, search query and any references the server returned.
`--async` awaits the agent query. Both upload options use the asynchronous
adapter and exit without running the agent. For a Wikipedia summary,
install `wikipedia` and use the article title. This reads from Wikipedia
and stores the summary on LightRAG.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/17_lightrag.py --upload-topic "Manchester United F.C."
```

Once the summary is indexed, ask about it.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/17_lightrag.py --question "In what year did Manchester United change their name?"
```

For a separate example of `Knowledge.ainsert`, see the
[coffee guide](../rag/agentic_rag_with_lightrag.py).

## Search ClickHouse and recall a question

[ClickHouse search](18_clickhouse.py) writes a generated table in the
`ai` database. It asks OpenAI for embeddings and an answer, which can incur
charges. The script tries to remove just its table on exit. An interruption
can leave data behind. Use a disposable development server.

Set `CLICKHOUSE_PASSWORD` to the same development password in both terminals.
In one terminal, start a local server with JSON columns and vector indexes.
Docker may download the image. Wait for startup before running Python.

```bash
docker run --rm -p 127.0.0.1:8123:8123 \
  -e CLICKHOUSE_DB=ai -e CLICKHOUSE_USER=ai -e CLICKHOUSE_PASSWORD \
  --ulimit nofile=262144:262144 clickhouse/clickhouse-server
```

In the other terminal, install `clickhouse-connect[async]>=1.7.2,<2`,
`sqlalchemy` and `openai`. Run one command from the repository root.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/18_clickhouse.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/18_clickhouse.py --history
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/18_clickhouse.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/18_clickhouse.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/18_clickhouse.py --remove-by metadata
```

Look for the table name, search query and Massaman curry ingredients.
The search uses L2 distance to match the HNSW index. With `--history`,
the agent reads the first question from a temporary SQLite session.
`--async` awaits ingestion, retrieval and generation in one event loop.
The adapter still embeds the query synchronously. The two removal options
request deletion by name or the `doc_type` field before table cleanup.
The message confirms the request, without checking how many rows changed.

To ask about Agno instead, save the [agent guide](https://docs.agno.com/agents/overview.md)
as a local UTF-8 file. Use content you can send to OpenAI.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/18_clickhouse.py --async --agent-guide agents.md
```

Stop the server with Ctrl+C when finished.

## Compare vector and hybrid search on MongoDB Atlas

[Atlas search](19_mongodb.py) needs Atlas Search and Vector Search.
Every run writes a new collection and indexes to the `agno` database.
The script drops only that collection on exit. A failed cleanup can
leave the collection and indexes behind. The database can persist.
OpenAI receives the text, query and retrieved passage. Charges can apply.

For local development, leave `ATLAS_DEMO_URI` unset and start Atlas Local
in a separate terminal. Docker may download the image.

```bash
docker run --rm -p 127.0.0.1:27017:27017 mongodb/mongodb-atlas-local:8.0.3
```

Alternatively, set `ATLAS_DEMO_URI` to a dedicated [Atlas](https://www.mongodb.com/docs/atlas/getting-started/)
development cluster URI. The account needs permission to list, create,
read, write and drop collections and manage search indexes. Hosted usage
can incur additional charges.

Wait for Atlas to start. Install `pymongo>=4.17,<5` and `openai`. Run one
command from the repository root.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/19_mongodb.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/19_mongodb.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/19_mongodb.py --hybrid --question "Does Massaman curry contain peanuts?"
```

Look for the generated collection, search query and recipe answer.
The example checks that the indexes are queryable and return data.
It reuses an existing embedding while polling for up to two minutes.
`--async` uses the async vector search path. `--hybrid` uses synchronous
search to combine vector and keyword rankings. The script creates the
second text index named `default` on `content` for that mode. Stop Atlas
Local with Ctrl+C when finished.

For either script, install `pypdf` and add `--pdf recipes.pdf` to use a small
text PDF containing a Massaman curry recipe. Choose a file you can share
with OpenAI and your database provider.

## Try another server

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
