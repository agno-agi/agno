# Data agents

## Review a view before creating it

[Approve a fixed query](approve_view.py) uses a temporary SQLite database. Set `OPENAI_API_KEY`. Each run sends a request to OpenAI and continuing the run can incur another charge.

```bash
uv pip install -e "libs/agno[sqlite,openai]"
python cookbook/99_docs/tutorials/data_agents/approve_view.py
```

Read the SQL before deciding. Press Enter to decline and look for `No view was created.` Run again and type `y` to create the view. The database reports two active Pro subscriptions and one Starter. The model can only request this fixed statement. All rows and the view disappear on exit.

## Set up the PostgreSQL examples

The following lessons use two PostgreSQL databases and send sample data and queries to OpenAI. Model and embedding requests can incur charges. Use disposable databases with fictional data.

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

## Inspect the schema first

[Query the warehouse](query_warehouse.py) after setting up the two test databases and the sample table above. This example uses the writable database for sessions and needs no vector index. The model can see the sample schema and query results. Use a dedicated non-owner warehouse role with read access only to the sample table. The transaction default is an extra precaution. The database grants determine which SQL is permitted.

```bash
uv pip install -e 'libs/agno[openai,postgres,sql]'
python cookbook/99_docs/tutorials/data_agents/query_warehouse.py
```

Look for table inspection, a SELECT and a count of two. The printed tool names show which steps the model actually took. Change the question to the Starter plan and expect one active subscription.
