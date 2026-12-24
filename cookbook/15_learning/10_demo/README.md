# Inspect learning in AgentOS

Set up [PostgreSQL with pgvector](../README.md#shared-knowledge) first. Use a private demo database and the same `LEARNING_DB_URL` for all three commands. Check the configured stores, seed sample conversations for Alice and Ben, then start the local API. Seeding makes multiple paid requests and can add records on every run.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Run these commands in order.

### [agents.py](agents.py)

Build an operations assistant with six learning stores, including shared PgVector knowledge.

```bash
.venvs/demo/bin/python cookbook/15_learning/10_demo/agents.py
```

### [seed.py](seed.py)

Run sample conversations for two users and inspect the stores that received updates.

```bash
.venvs/demo/bin/python cookbook/15_learning/10_demo/seed.py
```

### [run.py](run.py)

Build the local AgentOS app and open http://localhost:7777/learnings.

```bash
.venvs/demo/bin/python cookbook/15_learning/10_demo/run.py
```

## Inspect the results

Open [the local API](http://localhost:7777/learnings) to browse profiles, memories, session context, entities and decisions. Check [the API docs](http://localhost:7777/docs) for filters. Stop the server with Ctrl+C.

Shared lessons live in the vector store. Look for `save_learning` and `search_learnings` in the seed output. Compare what Alice teaches the assistant with its answer to Ben. The model decides which tools to call, so some stores may stay empty.

For a fresh run, point `LEARNING_DB_URL` at another disposable database. For examples using the API, see [AgentOS learnings](../../05_agent_os/11_learnings/).
