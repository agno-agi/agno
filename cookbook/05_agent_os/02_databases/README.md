# AgentOS databases and files

## See which database an agent uses

Start [basic.py](basic.py) from the repository root in an activated environment. The agent leaves its database unset. AgentOS creates the tables in `tmp/databases.db` at startup. You can check the configuration without a model key.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai
python cookbook/05_agent_os/02_databases/basic.py
```

In another terminal, compare the server and agent database IDs.

```bash
curl -fsS http://127.0.0.1:7777/config | jq '.os_database, .agents[0].db_id'
```

Both should say `agent-os-default-db`. An agent, team or workflow with its own database keeps it. Set `auto_provision_dbs=False` if you manage the schema separately.

Stop the server with Ctrl+C before trying another example. SQLite files remain under `tmp/`. All six examples expose an `app()` factory and serve an unauthenticated API on `127.0.0.1:7777`. Keep the port private and use disposable data. Set `OPENAI_API_KEY` privately on the server for model requests. Model calls, cloud storage and transfers can incur charges.

## Fetch a file and choose whether to keep it

[media_storage_delete.py](media_storage_delete.py) stores files under `tmp/session_media/` and saves a reference in `tmp/local_media_delete.db`. Start the server with the key set.

```bash
python cookbook/05_agent_os/02_databases/media_storage_delete.py
```

In a second terminal with `curl` and `jq`, send a synthetic CSV and fetch the original bytes. The agent can send the file to OpenAI. Use the same shell for the following commands.

```bash
base=http://127.0.0.1:7777
sid=$(python -c 'import uuid; print(uuid.uuid4())')
printf 'color,seats\nblue,5\n' | curl -fsS "$base/agents/media-delete-agent/runs" \
  -F "session_id=$sid" -F stream=false -F 'message=How many blue seats?' \
  -F 'files=@-;filename=seats.csv;type=text/csv' | jq '.status, .content'
key=$(curl -fsS "$base/sessions/$sid" | jq -er 'first(.chat_history[].files[]?.media_reference.storage_key | select(. != null))')
curl -fsS "$base/sessions/$sid/media/${key:?Missing storage key}"
```

Look for `blue,5`. Deleting just the session leaves the bytes on disk. To remove both, request cleanup **when you delete the session**. The server needs the stored reference to find the file. Run this only for the disposable session you just created.

```bash
curl -fsS -X DELETE "$base/sessions/${sid:?Missing session ID}?delete_media=true"
test ! -e "tmp/session_media/${key:?Missing storage key}" && echo "File removed"
```

Cleanup is best effort. Check storage even after HTTP 204. To try this with S3, use the setup below and append `--s3` to the server command. This uses `tmp/agentos_media_delete.db`. Grant delete access only to the disposable prefix and check the bucket instead of the local path.

## Change the database

- [postgres.py](postgres.py) connects to an isolated development database on port 5532 using the settings from [run_pgvector.sh](../../scripts/run_pgvector.sh). Start with the synchronous adapter, then restart with the async setting. Look for `agent-os-postgres-sync` and `agent-os-postgres-async` in `/config`.
- [surreal.py](surreal.py) uses the local defaults from [run_surrealdb.sh](../../scripts/run_surrealdb.sh). Set `SURREALDB_URL`, `SURREALDB_USER`, `SURREALDB_PASSWORD`, `SURREALDB_NAMESPACE` and `SURREALDB_DATABASE` to use a different test instance.

```bash
uv pip install -e "libs/agno[postgres]"
python cookbook/05_agent_os/02_databases/postgres.py
AGENTOS_USE_ASYNC_POSTGRES=true python cookbook/05_agent_os/02_databases/postgres.py
```

```bash
uv pip install -e "libs/agno[surrealdb]"
python cookbook/05_agent_os/02_databases/surreal.py
```

## Generate files in cloud storage

Choose a private, disposable bucket. Limit credentials to the required operations under `agno/agentos/files/`. Attach a sample CSV and ask the agent to generate a new one with a totals row. Inspect the session for the references to the input and output.

- [S3](s3_media_storage.py) uses AWS credentials, `AGNO_FILE_OUTPUT_S3_BUCKET` and `AWS_REGION`. Match the region to the bucket so the signed URL works.
- [GCS](gcs_media_storage.py) uses `AGNO_FILE_OUTPUT_GCS_BUCKET` and Google Application Default Credentials. You can also set `GOOGLE_APPLICATION_CREDENTIALS` to a service account file and `GCP_PROJECT` to your project.

```bash
uv pip install -e "libs/agno[s3]" python-docx reportlab
python cookbook/05_agent_os/02_databases/s3_media_storage.py
```

```bash
uv pip install -e "libs/agno[gcs]" python-docx reportlab
python cookbook/05_agent_os/02_databases/gcs_media_storage.py
```

## Backend reference

| Backend | Import | Connection | Required service |
|---|---|---|---|
| SQLite | `from agno.db.sqlite import SqliteDb` | `SqliteDb(db_file="tmp/agent_os.db")` | None |
| JSON | `from agno.db.json import JsonDb` | `JsonDb(db_path="tmp/agent_os_json")` | None |
| Postgres | `from agno.db.postgres import PostgresDb` | `PostgresDb(db_url="postgresql+psycopg://user:pass@host:5432/db")` | PostgreSQL |
| MySQL | `from agno.db.mysql import MySQLDb` | `MySQLDb(db_url="mysql+pymysql://user:pass@host:3306/db")` | MySQL |
| MongoDB | `from agno.db.mongo import MongoDb` | `MongoDb(db_url="mongodb://localhost:27017", db_name="agno")` | MongoDB |
| Redis | `from agno.db.redis import RedisDb` | `RedisDb(db_url="redis://localhost:6379/0")` | Redis |
| Valkey | `from agno.db.valkey import ValkeyDb` | `ValkeyDb(host="localhost", port=6379)` | Valkey |
| DynamoDB | `from agno.db.dynamo import DynamoDb` | `DynamoDb()` | AWS DynamoDB and `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |
| Firestore | `from agno.db.firestore import FirestoreDb` | `FirestoreDb(project_id="my-project")` | Firestore and Application Default Credentials |
| GCS JSON | `from agno.db.gcs_json import GcsJsonDb` | `GcsJsonDb(bucket_name="my-bucket")` | GCS and Application Default Credentials |
| SingleStore | `from agno.db.singlestore import SingleStoreDb` | `SingleStoreDb(db_url="mysql+pymysql://user:pass@host:3306/db")` | SingleStore |
| SurrealDB | `from agno.db.surrealdb import SurrealDb` | `SurrealDb(client=None, db_url=..., db_creds=..., db_ns=..., db_db=...)` | SurrealDB |
| ClickHouse | `from agno.db.clickhouse import ClickhouseDb` | `ClickhouseDb(host="localhost", database="agno")` | **Traces only; not a general AgentOS persistence backend** |
| In-memory | `from agno.db.in_memory import InMemoryDb` | `InMemoryDb()` | None; process-local and non-durable |

Neon and Supabase use the Postgres wire protocol, so pass their connection
strings to `PostgresDb` rather than using a separate adapter. For asynchronous
Postgres, import `AsyncPostgresDb` and use a
`postgresql+psycopg_async://...` URL.

ClickHouse implements the trace and span surface. Use a row store such as
Postgres for sessions, memories, knowledge, evals, and components.

## External media storage

The database above stores the conversation; `media_storage` decides where the
file bytes go. Pass a backend to `AgentOS(media_storage=...)` and uploaded and
generated files are written to object storage, leaving a `MediaReference` in the
session row instead of base64. Media is then served through
`GET /sessions/{session_id}/media/{storage_key}`.

| Backend | Import | Connection | Required service |
|---|---|---|---|
| Local | `from agno.media.storage.local import LocalMediaStorage` | `LocalMediaStorage(base_path="tmp/media")` | None |
| S3 | `from agno.media.storage.s3 import S3MediaStorage` | `S3MediaStorage(bucket="my-bucket")` | S3 and `agno[s3]` |
| GCS | `from agno.media.storage.gcs import GCSMediaStorage` | `GCSMediaStorage(bucket="my-bucket")` | GCS and `agno[gcs]` |

Each backend has an `Async` counterpart for asynchronous applications.

## Optional migration

Provisioning handles a new database automatically. To migrate an existing
test database, back it up first and use its ID from `/config` with
`POST /databases/{db_id}/migrate`. The default target is the latest version.
Review any explicit `target_version` before running a downgrade.
