# Choose a database

Start with the [SQLite workflow](sqlite/sqlite_for_workflow.py). It runs two Python steps and reads the result from the database. Run from the repository root in the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/sqlite/sqlite_for_workflow.py
```

Look for a Monday newsletter outline, a new session ID and one saved run. This example creates a fresh session each time. To resume an existing session, try the [quickstart](../00_quickstart/).

## Compare the same task across backends

Each guide lists the dependencies, connection settings and scripts for that backend. Use an isolated test instance. The examples can create tables or collections and write records. Cloud services can incur charges.

| Backend | What to try |
| --- | --- |
| [In memory](in_memory/) | Inspect the session before the process exits. |
| [JSON files](json_db/) | Open the records under `tmp/storage/json/`. |
| [SQLite](sqlite/) | Run locally with [sync or async](sqlite/README.md#async) access. |
| [PostgreSQL](postgres/) | Try [async access](postgres/README.md#async) or [share an engine](postgres/shared_engine.py) with a filesystem. |
| [MySQL](mysql/) | Compare a Python workflow with an [async blog workflow](mysql/async_mysql_for_workflow.py) that calls a model. |
| [SingleStore](singlestore/) | Read back a workflow from a SQL server. |
| [MongoDB](mongo/) | Save session documents with the sync or [async client](mongo/README.md#async). |
| [Redis](redis/) and [Valkey](valkey/) | Inspect the keys created by a run. |
| [SurrealDB](surrealdb/) | Read records in the cookbook namespace. |
| [DynamoDB](dynamodb/) and [Firestore](firestore/) | Inspect session and run records in a dedicated cloud account. |
| [Google Cloud Storage](gcs/) | Store session data as JSON objects in a test bucket. |

Agent examples use a follow-up question to exercise history. Teams save a structured briefing. A draft, a review and the leader's response produce three saved runs when both members participate.

Agents, teams and the async MySQL workflow make billable model calls. The SurrealDB examples use Claude for agents and teams. The others use GPT-6.1 Terra. All other workflow examples run without a model key.
