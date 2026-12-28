# Image search

Turn a collection of image URLs into a searchable gallery. A Gemini agent describes each image. PgVector indexes the descriptions so you can search by subject, scene or style. The [single-script version](../09_image_extraction_to_vectordb/) uses a temporary local index.

Run [run.py](run.py) to start the app. Files beginning with an underscore supply the configuration, storage, schemas and workflow.

## Run the app

From the Agno repository root, install the local SDK in a fresh environment. The older generated `requirements.txt` pins Agno 2.6.9. Use the checkout for this version of the app.

```bash
uv venv .venvs/image_search --python 3.12
source .venvs/image_search/bin/activate
uv pip install -e "libs/agno[os,google]" "fastapi[standard]" pgvector "psycopg[binary]"
```

Set `GOOGLE_API_KEY` and point `IMAGE_SEARCH_DB_URL` at a dedicated development PostgreSQL database with pgvector. The default connection matches the local database started by `./cookbook/scripts/run_pgvector.sh`. The app writes workflow runs, image descriptions and embeddings to that database.

```bash
python cookbook/23_data_labeling/28_image_search/run.py
```

Open [the local gallery](http://127.0.0.1:7777/ui). Keep this unauthenticated demo on your machine. The page loads its UI libraries from public CDNs. Stop the server with Ctrl+C. The database retains the indexed images and workflow runs.

1. Open [_settings.py](_settings.py) and review the 38 public sample URLs before indexing. To try a smaller collection, shorten `PICSUM_IDS` and restart the app.
2. Select **Index new images**. The workflow downloads images, sends them to Gemini and embeds the resulting descriptions. Indexing and searching can incur charges.
3. Open **Gallery** to inspect the captions and tags. Try a search such as `mountain lake`.

## What changes on each run

The app skips completed URLs. Another run retries missing images and leaves previously indexed descriptions in place. Use a separate development database to compare a new labeling prompt against the same URLs. `INGEST_CONCURRENCY` sets the maximum number of workers. Each worker reuses its own agent.

| Endpoint | Purpose |
| --- | --- |
| `GET /ui` | Serve [the gallery](public/index.html). |
| `GET /knowledge/content` | Read the stored image URLs, captions and tags. |
| `POST /knowledge/search` | Combine vector similarity with PostgreSQL text search. |
| `POST /workflows/image-ingest/runs` | Start the [ingest workflow](workflows/_ingest.py). |
| `GET /workflows/image-ingest/runs/{run_id}` | Poll the background run using the session ID. |

[_schemas.py](_schemas.py) defines the structured description and how it becomes searchable text. [_db.py](_db.py) connects the workflow and AgentOS routes to the same knowledge base.
