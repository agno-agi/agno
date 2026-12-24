# Firestore

Install `google-cloud-firestore`. Use Application Default Credentials and set `STORAGE_FIRESTORE_PROJECT` to a test project with a database. Allow reads and writes to the sample collections, including `cookbook_sessions` and `cookbook_runs`. Google Cloud charges can apply.

For this agent, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges.

Run from the repository root in the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/firestore/firestore_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [firestore_for_agent.py](firestore_for_agent.py) — Recall a travel plan across two calls and read its session from Firestore.
