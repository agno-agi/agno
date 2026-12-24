# Session and table examples

Install `sqlalchemy`. These scripts write separate local databases under `tmp/storage/`.

For these examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges.

Run from the repository root in the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/examples/multi_user_multi_session.py
```

Look for two runs for Alex and one for Sam. Change the city for one user and check that the other conversation stays separate.

## Examples

- [multi_user_multi_session.py](multi_user_multi_session.py) — Switch between two users and return to the first conversation.
- [selecting_tables.py](selecting_tables.py) — Choose SQLite table names and inspect the tables created by a run.
