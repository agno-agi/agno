# Firestore

Install `google-cloud-firestore`. Use Application Default Credentials and set `STORAGE_FIRESTORE_PROJECT` to a test project with a database. Allow reads and writes to the sample collections, including `cookbook_sessions` and `cookbook_runs`. Google Cloud charges can apply.

For the agent and team, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The two-step workflow needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/firestore/firestore_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [firestore_for_agent.py](firestore_for_agent.py) — Recall a travel plan across two calls and read its session from Firestore.
- [firestore_for_team.py](firestore_for_team.py) — Save a structured team briefing in Firestore and read the session back.
- [firestore_for_workflow.py](firestore_for_workflow.py) — Run a two-step content planner and read the workflow session from Firestore.
