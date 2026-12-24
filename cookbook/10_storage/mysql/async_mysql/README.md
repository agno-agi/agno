# Async MySQL

Install `sqlalchemy[asyncio]` and `asyncmy`. Set `STORAGE_ASYNC_MYSQL_URL` to a SQLAlchemy URL using `mysql+asyncmy://` and a dedicated test database. The client can create tables and write sample records.

For these examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/mysql/async_mysql/async_mysql_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [async_mysql_for_agent.py](async_mysql_for_agent.py) — Recall a travel plan across two calls and read its session from MySQL.
- [async_mysql_for_team.py](async_mysql_for_team.py) — Save a structured team briefing in MySQL and read the session back.
- [async_mysql_for_workflow.py](async_mysql_for_workflow.py) — Save the output of an async blog workflow in MySQL.
