# Distributed retrieval

Compare three ways to split search across a team. Look at the member responses to see what each reader found and how the Reviewer and Writer used it. Each script includes its sample records. Append `--async` for asynchronous indexing and streaming.

Run `./scripts/demo_setup.sh` from the repository root and set `OPENAI_API_KEY`. OpenAI embedding and model requests can incur charges. The team leader chooses when to delegate, so the exact calls can vary.

## Combine recipes with tips

[Distributed RAG with LanceDB](02_distributed_rag_lancedb.py) gives one reader a vector index of recipes. The other searches a separate hybrid index of kitchen tips. Both tables live in a temporary directory that the script removes on exit.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow
.venvs/demo/bin/python cookbook/03_teams/15_distributed_rag/02_distributed_rag_lancedb.py
```

Look for soup instructions and a tip to slice the galangal thickly. Append `--menu` to plan three courses and find out what to prepare ahead.

## Check the top match against a second source

[Distributed RAG with reranking](03_distributed_rag_with_reranking.py) uses Cohere to select one of three recipes after hybrid search. Another reader checks a separate set of notes. The example removes both temporary LanceDB tables on exit.

Set `CO_API_KEY` for Cohere. Reranking requests can incur charges. Check the log for errors because the adapter can return the original candidates if reranking fails.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow cohere
.venvs/demo/bin/python cookbook/03_teams/15_distributed_rag/03_distributed_rag_with_reranking.py
```

Look for tom kha gai and the note to add lime off the heat. Append `--advanced` to ask about making curry paste with a food processor.

## Compare two search methods in PostgreSQL

[Distributed RAG with PgVector](01_distributed_rag_pgvector.py) indexes the same recipes twice. Each reader retrieves one result, using vector or hybrid search. Look for the same soup in both results. Append `--menu` to retrieve all three recipes.

Use a disposable database. The script creates two uniquely named tables in the `ai` schema and drops them on exit. The extension and schema can remain, and a forced stop can leave tables behind.

Start PostgreSQL in another terminal with Docker. This can download the image. Wait until it accepts connections.

```bash
docker run --rm -p 127.0.0.1:55432:5432 -e POSTGRES_DB=ai -e POSTGRES_USER=ai -e POSTGRES_PASSWORD=ai agnohq/pgvector:18
```

Run the example in the original terminal. Stop the disposable database with Ctrl+C in its terminal when you finish.

```bash
uv pip install --python .venvs/demo/bin/python openai pgvector "psycopg[binary]" sqlalchemy
export COOKBOOK_DB_URL="postgresql+psycopg://ai:ai@127.0.0.1:55432/ai"
.venvs/demo/bin/python cookbook/03_teams/15_distributed_rag/01_distributed_rag_pgvector.py
```
