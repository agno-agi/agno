# Read a project or update a local database

Use the [demo environment](../README.md), install `openai` and set `OPENAI_API_KEY`.
Both the parent agent and provider agents can make paid model calls.
The SQLite examples also need `sqlalchemy`.

## Add a contact and read it back

```bash
.venvs/demo/bin/python cookbook/12_context/01_local_sources/database_read_write.py
.venvs/demo/bin/python cookbook/12_context/01_local_sources/restricted_writes.py
```

[Contact list](database_read_write.py) starts with Ada Lovelace. The agent
adds Grace Hopper, then checks the table through a separate SQLite connection
opened in read-only mode. Compare the answer with the two printed rows.

[Restricted writes](restricted_writes.py) exposes only `record_event` to
the writer. Look for a timestamp and a daily report entry. The 30-second
query timeout requires Python 3.11 or later. It applies only to reads.
Both scripts remove their temporary databases on exit.

## Inspect a project

[Project workspace](project_workspace.py) lets a provider search this
checkout and read source files. Run it only in a checkout whose contents
you can share with OpenAI.

```bash
.venvs/demo/bin/python cookbook/12_context/01_local_sources/project_workspace.py
```

Look for the provider and workspace implementations and the files excluded from search.
