# MongoDB

Install `pymongo`. Set `STORAGE_MONGO_URL` to the connection URI of your test MongoDB server. The scripts write to `cookbook_storage`. Allow the account to read records and create the necessary collections and indexes.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The two-step workflow needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/mongo/mongodb_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [mongodb_for_agent.py](mongodb_for_agent.py) — Recall a travel plan across two calls and read its session from MongoDB.
- [mongodb_for_team.py](mongodb_for_team.py) — Save a structured team briefing in MongoDB and read the session back.
- [mongodb_for_workflow.py](mongodb_for_workflow.py) — Run a two-step content planner and read the workflow session from MongoDB.

## Async

Install `pymongo>=4.9`. Set `STORAGE_MONGO_URL` to your test MongoDB server. Allow access to the `cookbook_storage` database. Run all calls in one event loop and close the client before that loop ends.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root.

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/mongo/async_mongodb_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

### Async examples

- [async_mongodb_for_agent.py](async_mongodb_for_agent.py) — Recall a travel plan across two calls and read its session from MongoDB.
- [async_mongodb_for_team.py](async_mongodb_for_team.py) — Save a structured team briefing in MongoDB and read the session back.
- [async_mongodb_for_workflow.py](async_mongodb_for_workflow.py) — Run a two-step content planner and read the workflow session from MongoDB.
