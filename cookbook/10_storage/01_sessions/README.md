# Sessions

Run from the repository root in the [demo environment](../README.md). These examples need `openai`, `sqlalchemy` and `OPENAI_API_KEY`. Model calls can incur charges.

## Separate users in SQLite

```bash
.venvs/demo/bin/python cookbook/10_storage/01_sessions/multi_user_multi_session.py
```

[Switch between Alex and Sam](multi_user_multi_session.py), then ask Alex's agent which city they chose. Look for Lisbon, two runs for Alex and one for Sam. Each execution creates new sessions.

[Choose table names](selecting_tables.py) and inspect the tables the agent created. Look for `travel_sessions` and `travel_runs`. Both examples write local databases under `tmp/storage/`.

## Review history in PostgreSQL

Follow the [PostgreSQL setup](../03_databases/postgres/) and set `STORAGE_POSTGRES_URL`. These examples write to the test database. Generating summaries makes additional model calls.

```bash
.venvs/demo/bin/python cookbook/10_storage/01_sessions/team_history.py
```

1. [Reuse a team session](team_history.py). Run twice to see the saved run count increase. Set `STORAGE_SESSION_ID` to a new value to start over.
2. [Read a saved summary](session_summary.py) after two turns.
3. [Read chat history](chat_history.py) and compare the last exchange with the full conversation.
4. [Compare summary limits](summary_limits.py). One summary uses the last run and the other uses the last three messages. Both sessions retain the entire conversation.
