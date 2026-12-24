# Vector databases

Set `OPENAI_API_KEY` for embeddings. Examples 03, 05, 06, 08–11 and the Elasticsearch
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
