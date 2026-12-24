# MySQL

Install `sqlalchemy` and `pymysql`. Set `STORAGE_MYSQL_URL` to a SQLAlchemy URL using `mysql+pymysql://` and a dedicated test database. The client can create tables and write sample records.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The two-step workflow needs no model key.

Run from the repository root in the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/mysql/mysql_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [mysql_for_agent.py](mysql_for_agent.py) — Recall a travel plan across two calls and read its session from MySQL.
- [mysql_for_team.py](mysql_for_team.py) — Save a structured team briefing in MySQL and read the session back.
- [mysql_for_workflow.py](mysql_for_workflow.py) — Run a two-step content planner and read the workflow session from MySQL.

See also the [async examples](async_mysql/).
