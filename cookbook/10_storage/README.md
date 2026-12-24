# Storage

Start with [a two-step workflow](sqlite/sqlite_for_workflow.py). Both steps are Python functions. The script writes a session to `tmp/storage/sessions.db`, reads it back and prints the run count. It needs SQLAlchemy and works without provider credentials.

From the repository root, run `./scripts/demo_setup.sh` if you need the demo environment, then run the example.

```bash
.venvs/demo/bin/python cookbook/10_storage/sqlite/sqlite_for_workflow.py
```

Look for a Monday newsletter outline and one saved run. Change the topic and run it again. Each execution creates a new session.

## Choose a backend

Agent examples use a follow-up question to exercise conversation history. Teams save a structured briefing. The run count includes member calls, so one draft and one review produce three runs with the leader’s response. Workflows show how to retrieve the stored run. Agent and team requests can incur provider charges. The async MySQL workflow also makes model calls. External databases require an isolated test instance with permission to create tables or collections and write records.

- Local storage — [in memory](in_memory/), [JSON](json_db/), [SQLite](sqlite/) and [async SQLite](sqlite/async_sqlite/).
- SQL servers — [PostgreSQL](postgres/), [async PostgreSQL](postgres/async_postgres/), [MySQL](mysql/), [async MySQL](mysql/async_mysql/) and [SingleStore](singlestore/).
- Other stores — [MongoDB](mongo/), [async MongoDB](mongo/async_mongo/), [Redis](redis/), [Valkey](valkey/), [SurrealDB](surrealdb/), [DynamoDB](dynamodb/), [Firestore](firestore/) and [Google Cloud Storage](gcs/).
- [More SQLite examples](examples/) cover user and session IDs and custom table names.

## Save and retrieve conversations

Install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Follow [PostgreSQL setup](postgres/) and set `STORAGE_POSTGRES_URL`. The scripts write to the test database. Summaries require additional model calls.

```bash
.venvs/demo/bin/python cookbook/10_storage/01_persistent_session_storage.py
```

1. [Reuse a team session](01_persistent_session_storage.py). Run twice to see the saved run count increase. Set `STORAGE_SESSION_ID` to a new value to start over.
2. [Read a saved summary](02_session_summary.py) after two turns.
3. [Read chat history](03_chat_history.py) and compare the last turn with the full conversation.
4. [Compare summary limits](04_session_summary_limits.py). The summary manager selects the last run or the last three messages from matching conversations. Both sessions retain all their runs.

## Store media

The scripts below send the [sample diagram](../04_workflows/assets/step_io_flow.png) or a file request to OpenAI. They need `openai`, `sqlalchemy` and `OPENAI_API_KEY`. To use another PNG, set `MEDIA_IMAGE_PATH` to a file you can share. Session rows stay in `tmp/storage/media.db` except for the deletion example, which uses in-memory SQLite. If an upload fails, a row may still contain the original inline bytes.

```bash
.venvs/demo/bin/python cookbook/10_storage/05_media_storage_local.py
```

Inspect the storage key and byte count. [Local storage](05_media_storage_local.py) writes under `tmp/storage/media/`. For the local, S3 or GCS example, try `--url` with a trusted public HTTPS image. Add `--persist-url` to download and store a copy. Do not use private or signed links.

### Cloud setup

Use an existing, private test bucket. Object operations and model requests can incur charges. Objects under `cookbook/media/<session_id>/` remain after each run. Keep session data and any signed links private.

- For S3, install `boto3`, use an AWS profile or role with object read and write access, set `MEDIA_S3_BUCKET` and configure your region with `AWS_REGION` or your profile.
- For GCS, install `google-cloud-storage`, set `MEDIA_GCS_BUCKET` and configure Application Default Credentials with object read and write access. Set `GCP_PROJECT` if needed. Generating signed links may require signing credentials.

| Example | What to inspect |
| --- | --- |
| [S3 upload](06_media_storage_s3.py) | The object key and size stored in the session |
| [Second turn](07_media_storage_multiturn.py) | Downloaded bytes match the first image before the follow-up question |
| [GCS upload](08_media_storage_gcs.py) | The GCS reference after a successful upload |
| [Caption workflow](10_media_storage_workflow.py) | The stored image reference after two text-producing steps |
| [CSV generation](11_media_storage_file_generation.py) | A byte-for-byte copy under `tmp/storage/<session_id>/planets.csv` |

### Deletion example

[Session deletion](09_media_storage_delete.py) requires the explicit `--delete-example` flag plus permission to list the example prefix and delete S3 objects. It creates two fresh sessions and images under a unique `cookbook/delete-demo/` prefix, deletes both sessions and requests object cleanup only for the second one. Expect two objects after default deletion and one after the sweep. Cleanup is best effort. Check the printed prefix for remaining objects, including earlier versions if the bucket uses versioning.

### Upgrade before enabling media storage

A stored reference changes the shape of media inside an existing column. Older readers may require a URL, path or inline bytes and can reject an entire session list when one row contains only a reference. Upgrade all readers before enabling media storage. Once you write references, rolling back to an older reader can make those rows unreadable.

See the [test log](TEST_LOG.md) for local coverage and service gaps.
