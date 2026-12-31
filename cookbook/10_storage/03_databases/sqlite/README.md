# SQLite

Install `sqlalchemy`. The example writes to `tmp/storage/sessions.db`. SQLite creates the file and tables on first use.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/sqlite/sqlite_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

## Examples

- [sqlite_for_agent.py](sqlite_for_agent.py) — Recall a travel plan across two calls and read its session from SQLite.
- [sqlite_for_team.py](sqlite_for_team.py) — Save a structured team briefing in SQLite and read the session back.
- [sqlite_for_workflow.py](sqlite_for_workflow.py) — Run a two-step content planner and read the workflow session from SQLite.

## Async

Install `sqlalchemy[asyncio]` and `aiosqlite`. The example writes to `tmp/storage/async_sessions.db`. The client is closed before the event loop exits.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root.

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/sqlite/async_sqlite_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

### Async examples

- [async_sqlite_for_agent.py](async_sqlite_for_agent.py) — Recall a travel plan across two calls and read its session from SQLite.
- [async_sqlite_for_team.py](async_sqlite_for_team.py) — Save a structured team briefing in SQLite and read the session back.
- [async_sqlite_for_workflow.py](async_sqlite_for_workflow.py) — Run a two-step content planner and read the workflow session from SQLite.
