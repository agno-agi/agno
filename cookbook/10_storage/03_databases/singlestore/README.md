# SingleStore

Install `sqlalchemy` and `pymysql`. Set `STORAGE_SINGLESTORE_URL` to a SQLAlchemy URL using `mysql+pymysql://` for a disposable SingleStore database. The client can create tables and write session data. Verify connection security for your deployment before using sensitive data.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The two-step workflow needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/singlestore/singlestore_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [singlestore_for_agent.py](singlestore_for_agent.py) — Recall a travel plan across two calls and read its session from SingleStore.
- [singlestore_for_team.py](singlestore_for_team.py) — Save a structured team briefing in SingleStore and read the session back.
- [singlestore_for_workflow.py](singlestore_for_workflow.py) — Run a two-step content planner and read the workflow session from SingleStore.
