# Async PostgreSQL

Install `sqlalchemy[asyncio]` and `psycopg[binary]`. Set `STORAGE_POSTGRES_URL` to a test database using `postgresql+psycopg://`. Allow the account to create the example schema and tables and write session data. The client is closed in the same event loop.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/postgres/async_postgres/async_postgres_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

## Examples

- [async_postgres_for_agent.py](async_postgres_for_agent.py) — Recall a travel plan across two calls and read its session from PostgreSQL.
- [async_postgres_for_team.py](async_postgres_for_team.py) — Save a structured team briefing in PostgreSQL and read the session back.
- [async_postgres_for_workflow.py](async_postgres_for_workflow.py) — Run a two-step content planner and read the workflow session from PostgreSQL.
