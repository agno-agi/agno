# Data agents

These lessons use two PostgreSQL databases and send sample data and queries to OpenAI. Model and embedding requests can incur charges. Use disposable databases with fictional data.

- Set `AGENT_DB_URL` to a writable application database with [pgvector](https://docs.agno.com/knowledge/vector-stores/pgvector/overview).
- Set `READONLY_WAREHOUSE_URL` to a different database with a separate role that can read only the sample table. Use `postgresql+psycopg://user:password@host:port/database` for both URLs. The code checks the URL fields. Database permissions must enforce read-only access because SQLTools can execute model-written SQL.
- Set `OPENAI_API_KEY` for both examples. For the service also set a fresh `OS_SECURITY_KEY` in both terminals.

Ask a database owner to prepare this fixture in an empty analytics database. Use the restricted role only for querying it.

```sql
CREATE TABLE subscriptions (plan text, ended_at date);
INSERT INTO subscriptions VALUES
    ('Pro', NULL), ('Pro', NULL), ('Pro', '2025-04-30'), ('Starter', NULL);
```

## Ask a grounded question

Run from the repository root in an activated environment.

```bash
uv pip install -e 'libs/agno[openai,os,postgres,pgvector,sql]'
python cookbook/99_docs/tutorials/data_agents/data_agent.py
```

[Ground the query](data_agent.py) stores the active-subscription rule in a fresh application table and attempts to remove that table on exit. Look for a knowledge search followed by a SQL query. Two Pro subscriptions have no end date. The instructions request this order. For mandatory retrieval, fetch the rule before calling the agent.

## Serve and embed

[Serve the agent](serve_data_agent.py) imports the connection helper from `data_agent.py`. Run one mode at a time on loopback. The default uses personal learning. The service stores sessions and learning state in the application database.

```bash
python cookbook/99_docs/tutorials/data_agents/serve_data_agent.py
```

```bash
curl --fail-with-body http://127.0.0.1:7777/agents/data-agent/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=How many Pro subscriptions have no end date?' \
  -F 'user_id=demo-user' -F 'session_id=plan-review' -F 'stream=false'
```

Stop with Ctrl+C and try the alternate mode.

```bash
python cookbook/99_docs/tutorials/data_agents/serve_data_agent.py --shared
```

This publishes tools for searching and saving reusable corrections in the persistent `tutorial_warehouse_learnings` table. The default namespace is global. Only use this option with one trusted group and fictional data. Ask the agent to remember that active subscriptions have no end date. A shared key does not establish user identity or enforce tenant isolation.
