# Vector databases

Set `OPENAI_API_KEY` for embeddings or the agent model. These calls can incur
charges. Use development services and install the packages listed for the
script you choose.

## Try embedded search

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/local_stores.py
```

With `chromadb`, `lancedb`, `pyarrow` and `openai` installed, compare the top
passages returned by Chroma vector search and LanceDB hybrid search for the
same question. Look for the French press passage about a plunger. Chroma
runs in memory and LanceDB uses a temporary directory.

## Ask an agent to find a recipe

[Search a local index](local_agent.py) uses two sample notes. Choose one
store and install its packages alongside `openai` in the Agno environment.

| Store | Packages | Local index |
| --- | --- | --- |
| `chroma` (default) | `chromadb` | Temporary directory |
| `lancedb` | `lancedb pyarrow` | Temporary directory |
| `qdrant` | `qdrant-client` | In memory, no server |

Run one command from the repository root.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/local_agent.py chroma
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/local_agent.py lancedb --hybrid
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/local_agent.py qdrant --async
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

[Remove vectors](remove_vectors.py) builds a fresh three-recipe index
and a temporary SQLite catalog. Install `sqlalchemy` alongside `openai` and
your chosen store's packages. This lesson calls only the embedding model.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/remove_vectors.py chroma
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/remove_vectors.py chroma --by-metadata
```

Substitute `lancedb` or `qdrant` for `chroma` to try another store. The first
command removes Draft curry by name. The second removes both drafts by edition.
Published curry stays searchable and the catalog keeps all three entries
until the temporary directory closes.

## Ask a PgVector agent

Use a disposable PostgreSQL server for PgVector search and history. Install
`openai`, `pgvector`, `sqlalchemy` and `psycopg[binary]`. Start the server in a
separate terminal with port 5532 free. Wait until it accepts connections.
Stop it with Ctrl+C after the examples. This removes its temporary data.

```bash
docker run --rm --tmpfs /var/lib/postgresql:rw \
  -e POSTGRES_USER=ai -e POSTGRES_PASSWORD=ai -e POSTGRES_DB=ai \
  -p 127.0.0.1:5532:5432 agnohq/pgvector:18
```

Run [PgVector search](pgvector_search.py) from the repository root.
Start with the first command and choose a variation.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pgvector_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pgvector_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pgvector_search.py --hybrid
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pgvector_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pgvector_search.py --remove-by metadata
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

[Recall the first question](pgvector_history.py) uses the same PostgreSQL
server for hybrid retrieval and two agent runs. Look for a recipe answer,
then the earlier question from the `soup` session.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pgvector_history.py
```

Both examples create a separate vector table per run and try to remove
it on exit. A failed setup or cleanup can leave a table behind. On a
persistent server, the vector extension and schemas can remain. **The history example retains the conversation and run records** in the printed schema until
the disposable server stops. Use a dedicated development database.

## Query a retriever built outside Agno

Run one of the following commands after installing `openai` and its
additional packages. Both examples index the [included sample](../../testing_resources/state_of_the_union.txt)
and ask about the first radio and television broadcasts. Look for the
search query and the years 1923 and 1947. OpenAI receives the text and query.

| Example | Additional packages | What owns the index |
| --- | --- | --- |
| [LangChain](langchain_retriever.py) | `langchain-chroma`, `langchain-openai`, `langchain-text-splitters` | LangChain builds and reopens a temporary Chroma collection. |
| [LlamaIndex](llamaindex_retriever.py) | `llama-index-core`, `llama-index-embeddings-openai` | LlamaIndex splits a text file and builds an in-memory index. |

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/langchain_retriever.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/llamaindex_retriever.py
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

Install `surrealdb==2.0.0` and `openai`. [SurrealDB search](surrealdb_search.py)
creates an in-memory database. Both connections close after the run.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/surrealdb_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/surrealdb_search.py --async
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
python cookbook/11_knowledge/05_integrations/vector_dbs/milvus_search.py
python cookbook/11_knowledge/05_integrations/vector_dbs/milvus_search.py --async --hybrid
python cookbook/11_knowledge/05_integrations/vector_dbs/milvus_search.py --remove
```

[Milvus Lite search](milvus_search.py) creates a temporary database and closes
its local server on exit. `--hybrid` combines dense embeddings with sparse
word matches. Indexing and search happen in the same process because the
adapter hashes words with Python's process-specific hash. `--remove`
removes the recipe by name and checks that the name is absent. Filtering
on metadata is unreliable with this schema because the adapter writes it
as a JSON string.

## Search an Upstash development index

[Upstash search](upstash_search.py) writes to a serverless index. Create a
development index with a hosted embedding model in the
[Upstash Console](https://console.upstash.com). Install `upstash-vector==0.8.0`
and `openai`. Set `UPSTASH_VECTOR_REST_URL`, `UPSTASH_VECTOR_REST_TOKEN`
and `OPENAI_API_KEY`. Both providers receive recipe text and can charge for use.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/upstash_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/upstash_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/upstash_search.py --remove-by metadata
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

[Redis](redis_search.py) and [Valkey](valkey_search.py) both search for the ingredients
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
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/redis_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/redis_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/redis_search.py --hybrid
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/redis_search.py --remove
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
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/valkey_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/valkey_search.py --async
```

Look for the same ingredients returned by nearest-neighbor search. The
async path moves the synchronous GLIDE operations to worker threads.
For either server, install `pypdf` and add `--pdf recipes.pdf` to use a
small text PDF containing a Massaman curry recipe you can send to OpenAI.

## Inspect LightRAG references

[LightRAG](lightrag_search.py) queries an existing graph by default. Start a
dedicated development server on `http://localhost:9621` or set
`LIGHTRAG_SERVER_URL` to a trusted server. Set `LIGHTRAG_API_KEY` for
servers that require it. The server and its model providers can retain
content and charge for processing. Agno sends retrieved answers and
references to OpenAI. The wrapper does not enforce filters or per-user
isolation.

Install `openai` and `httpx`. With an indexed graph, replace the question
below with one your documents can answer.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/lightrag_search.py --question "What skills does Jordan Mitchell have?"
```

To start with the [sample CV](../../testing_resources/cv_1.pdf), use
the following command once. This **uploads the file**. LightRAG keeps it
until you remove it on the server. Check the returned document ID on the
server and wait for indexing before asking a question.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/lightrag_search.py --upload-pdf cookbook/11_knowledge/testing_resources/cv_1.pdf
```

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/lightrag_search.py --async
```

Look for the answer, search query and any references the server returned.
`--async` awaits the agent query. Both upload options use the asynchronous
adapter and exit without running the agent. For a Wikipedia summary,
install `wikipedia` and use the article title. This reads from Wikipedia
and stores the summary on LightRAG.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/lightrag_search.py --upload-topic "Manchester United F.C."
```

Once the summary is indexed, ask about it.

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/lightrag_search.py --question "In what year did Manchester United change their name?"
```

For a separate example of `Knowledge.ainsert`, see the
[coffee guide](../rag/agentic_rag_with_lightrag.py).

## Search ClickHouse and recall a question

[ClickHouse search](clickhouse_search.py) writes a generated table in the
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
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py --history
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py --remove-by metadata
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
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/clickhouse_search.py --async --agent-guide agents.md
```

Stop the server with Ctrl+C when finished.

## Compare vector and hybrid search on MongoDB Atlas

[Atlas search](mongodb_search.py) needs Atlas Search and Vector Search.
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
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/mongodb_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/mongodb_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/mongodb_search.py --hybrid --question "Does Massaman curry contain peanuts?"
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

## Compare recipe search on three development services

Choose one service below. Set `OPENAI_API_KEY`. Each run sends text and
queries to OpenAI and stores chunks in the selected service. Charges can
apply. Start with the built-in recipe. Use `--question` for another
question or install `pypdf` and add `--pdf recipes.pdf` for a small local
text PDF. The agent prints its search query and answer. If the tool returns
no recipe, the example stops. Check the printed resource name after an
interruption or failed cleanup.

### Weaviate

Use a development instance with permission to create and delete collections. For local search, start [Docker](https://docs.docker.com/get-docker/) and run the server in a second terminal. Wait for the HTTP and gRPC ports to be ready. See the [local quickstart](https://docs.weaviate.io/weaviate/quickstart/local) for alternatives.

```bash
docker run --rm -p 127.0.0.1:8080:8080 -p 127.0.0.1:50051:50051 cr.weaviate.io/semitechnologies/weaviate:1.28.4
```

Press Ctrl+C in the server terminal when finished. For [Weaviate Cloud](https://console.weaviate.cloud/), set `WCD_URL` and `WCD_API_KEY` and add `--cloud` to the Python command. Without that flag the example uses localhost. The script creates a new collection with an HNSW index and cosine distance and tries to drop only that collection on exit.

```bash
uv pip install weaviate-client==4.22.0 openai
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/weaviate_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/weaviate_search.py --hybrid-alpha 0.6
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/weaviate_search.py --async --hybrid-alpha 0.6
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/weaviate_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/weaviate_search.py --remove-by metadata
```

The default search uses only vectors. Hybrid alpha sets the vector weight
from 0 (keywords) to 1 (vectors). A filtered deletion request can match
zero objects. In particular, Weaviate searches serialized metadata as text.

### SingleStore

Set `SINGLESTORE_PASSWORD` to a fresh local password. Check the development image's [platform requirements](https://github.com/singlestore-labs/singlestoredb-dev-image#how-to-run-the-docker-image-on-apple-silicon) before starting Docker.

```bash
export ROOT_PASSWORD="$SINGLESTORE_PASSWORD"
docker run -d --rm --name recipes-singlestore --platform linux/amd64 -p 127.0.0.1:3306:3306 -e ROOT_PASSWORD ghcr.io/singlestore-labs/singlestoredb-dev:latest
unset ROOT_PASSWORD
```

Wait until `docker ps` reports a healthy container. Create the database and enter the same password at the prompt.

```bash
docker exec -it recipes-singlestore singlestore -u root -p -e "CREATE DATABASE IF NOT EXISTS AGNO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
```

Stop the disposable container with `docker stop recipes-singlestore` when finished. For a [cloud deployment](https://docs.singlestore.com/cloud/connect-to-singlestore/connect-with-mysql/connect-with-mysql-client/connect-to-singlestore-helios-using-tls-ssl/), use a development endpoint on port 3306 that requires TLS. Set `SINGLESTORE_HOST`, `SINGLESTORE_USERNAME`, `SINGLESTORE_PASSWORD` and `SINGLESTORE_SSL_CERT` (the CA certificate file path). Add `--cloud` to the Python command. Grant access to create, alter, query, write and drop tables in `AGNO`. The script tries to drop only the table it generated.

```bash
uv pip install PyMySQL sqlalchemy openai
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/singlestore_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/singlestore_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/singlestore_search.py --remove
```

SingleStore orders matches by dot product. The async example awaits
ingestion and the agent, but SQL calls still block. The removal example
deletes by name and checks for remaining rows.

### Pinecone

Use the [Pinecone quickstart](https://docs.pinecone.io/guides/get-started/quickstart) to create a dedicated **dense** index for your own 1,536-dimensional vectors. Choose cosine for the default command or dot product for `--hybrid`. Set `PINECONE_API_KEY` and set `PINECONE_DEMO_INDEX` to the matching ready index name. The key must allow listing and inspecting indexes and writing, querying and deleting vectors.

The adapter targets Pinecone SDK 5.4.2. Version 6 is unsupported here. Each run writes a fresh namespace and checks index statistics up to 20 times at one-second intervals. Seeing the namespace does not guarantee that all chunks are searchable yet. The script requests deletion of vectors only in that namespace. The index remains provisioned.

```bash
uv pip install pinecone==5.4.2 openai
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pinecone_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pinecone_search.py --async
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pinecone_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pinecone_search.py --remove-by metadata
```

The filtered deletion commands resolve matching IDs before requesting
deletion. A successful request can still match zero records.

Hybrid search adds BM25 sparse vectors to dense embeddings with equal weights. The encoder can download parameters and NLTK data at startup. For this mode, install `pinecone-text==0.11.0` and select a dot product index.

```bash
uv pip install pinecone-text==0.11.0
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/pinecone_search.py --hybrid
```

## Reserve temporary data for Cassandra and Couchbase

Use a development service with the permissions below. Start with the
built-in recipe. Choose `--pdf recipes.pdf` to load a local text PDF after
installing `pypdf`. Set `OPENAI_API_KEY` unless using Mistral. The model
provider receives text for embedding and generation. API and hosting
charges can apply. Each run prints the temporary resource name, search
query and answer. If interrupted, check the printed name for leftover data.

### Cassandra

Start a disposable Cassandra 5 node on loopback in another terminal.

```bash
docker run --rm --name recipes-cassandra -p 127.0.0.1:9042:9042 cassandra:5.0
```

Wait for the CQL listener. Check with `docker exec recipes-cassandra cqlsh -e "DESCRIBE CLUSTER"`. Stop the server with Ctrl+C when finished.

The example reserves a new keyspace for one local node before constructing the adapter. CassIO creates the table and storage-attached indexes during initialization. The script tries to drop only the keyspace it created. Use a disposable instance that allows this setup and cleanup.

```bash
uv pip install cassio==0.1.10 cassandra-driver==3.30.1 openai
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py --pdf recipes.pdf
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py --remove-by metadata
```

For Mistral, set `MISTRAL_API_KEY` and add `--mistral`. This switches both
the embedder and agent. Both configurations use 1,024 dimensions. Try the
[agent guide](https://docs.agno.com/agents/overview.md) saved as UTF-8
`agents.md` to change the question and source together.

```bash
uv pip install "mistralai>=2.0.0" "httpx2!=2.16.1"
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py --mistral
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/cassandra_search.py --async --mistral --agent-guide agents.md
```

### Couchbase

Use a development cluster with vector search and SQL++ sequential scans. To start a disposable server on loopback, run this in a second terminal.

```bash
docker run --rm --name recipes-couchbase -p 127.0.0.1:8091-8096:8091-8096 -p 127.0.0.1:11210:11210 couchbase:latest
```

Open [the local console](http://localhost:8091) and follow the [cluster setup guide](https://docs.couchbase.com/server/current/manage/manage-nodes/create-cluster.html). Enable Data, Search, Query and Index. Create a bucket named `recipe_bucket` and set `COUCHBASE_USER` and `COUCHBASE_PASSWORD` to your local credentials. Stop the container with Ctrl+C when finished.

For [Capella](https://cloud.couchbase.com/), use a development cluster with the same bucket. Set the two credential variables for that cluster and set `COUCHBASE_CONNECTION_STRING` to `couchbases://` followed by the hostname. Add `--capella` to the Python command. Without that flag the client uses loopback.

Grant permission to manage scopes, collections and scoped search indexes, query the collection and read and write its documents. The script reserves a new scope before creating the `recipes` collection and its index. Cleanup targets the index and that scope. The bucket remains.

```bash
uv pip install couchbase==4.6.2 openai
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/couchbase_search.py
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/couchbase_search.py --async --large
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/couchbase_search.py --remove-by name
.venv/bin/python cookbook/11_knowledge/05_integrations/vector_dbs/couchbase_search.py --remove-by metadata
```

The search index uses the embedder's dimension, normally 1,536. With
`--large`, the script uses 3,072 dimensions. It polls up to 60 times for
the first indexed document. More PDF chunks can arrive later.

In both examples, each removal command requests filtered deletion
before cleanup. A successful Couchbase request can match zero rows.
For a second question that reads chat history, see
[the ClickHouse example](clickhouse_search.py).

## Try another server

| Script | Setup and behavior |
| --- | --- |
| [Qdrant](qdrant_comparison.py) | Start `./cookbook/scripts/run_qdrant.sh`. Install `qdrant-client`, `fastembed` and `cohere`. The first hybrid search downloads a sparse model. |
| [Pinecone](managed_stores.py) | Install `pinecone` and set `PINECONE_API_KEY`. Uses a fresh namespace in `knowledge-demo`. The script can create a 1,536-dimension serverless index in AWS us-east-1. This index persists and can incur charges. |
| [PgVector](pgvector_comparison.py) | Start `./cookbook/scripts/run_pgvector.sh`. Install `pgvector`, `sqlalchemy`, `psycopg[binary]` and `cohere`. |
| [ScyllaDB](scylladb_search.py) | Use a local node on port 9042 with vector search and CassIO compatibility enabled. Install `scylla-driver` and `cassio`. The `agno_knowledge` keyspace persists. |
| [Elasticsearch](elasticsearch/README.md) | Try vector, asynchronous and hybrid search against a disposable local index. |

Set `COHERE_API_KEY` for the Qdrant and PgVector comparisons. Each prints
results for the same question using vector search, then hybrid search with
reranking. The order may be identical for this small sample.

The server examples attempt to remove just their generated collection,
namespace or table after the demo. A failed setup or cleanup can leave data behind.

## [Search a Cosmos DB MongoDB vCore index](cosmos_mongodb_search.py)

Use a dedicated test collection named `recipes` in an existing database. Each record needs a `name`, `content` and an `embedding` computed with `text-embedding-3-small` at 1,536 dimensions. Create the vector index on `embedding` before running the example.

Set `COSMOS_MONGODB_HOST` to the cluster hostname only. Set `COSMOS_MONGODB_DATABASE`, `COSMOS_MONGODB_USERNAME` and `COSMOS_MONGODB_PASSWORD` for a read-only account. Set `OPENAI_API_KEY` for the embedding and answer. The question and retrieved recipes go to OpenAI. Database and model calls can incur charges.

The script queries the existing index through PyMongo with TLS enabled. It never creates a collection or writes vectors. Look for up to three recipe names and a cited answer. Change the question to ask about another dish.

```bash
uv pip install agno pymongo openai
python cookbook/11_knowledge/05_integrations/vector_dbs/cosmos_mongodb_search.py
```
