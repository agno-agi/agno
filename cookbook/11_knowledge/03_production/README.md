# Production patterns

These small examples show how to combine sources, track updates and isolate
searches. Run from the repository root with `openai` installed and
`OPENAI_API_KEY` set. Embedding and generation can incur charges.

## Compare two tenants

```bash
.venv/bin/python cookbook/11_knowledge/03_production/multi_tenant.py
```

Install `qdrant-client` for the retrieval, lifecycle, tenant, error handling and AgentOS examples. Only AgentOS needs a running Qdrant server. The in-memory client may warn that payload indexes have no effect.

| Example | What to look for |
| --- | --- |
| [Multi-source RAG](multi_source_rag.py) | A single batch loads a local guide, a recipe PDF URL and a pricing policy. The agent should find a total of $12. Install `pypdf` and allow network access for the PDF. |
| [Knowledge lifecycle](knowledge_lifecycle.py) | Inspect catalog entries and search results separately as a price changes from $4 to $5. Removing vectors alone retains the catalog entry. All storage is in memory. |
| [Multi-tenant retrieval](multi_tenant.py) | North retrieves PostgreSQL and South retrieves DynamoDB from the shared collection. |
| [AgentOS](tenant_agent_os.py) | Serve two agents with separate search scopes over a shared catalog and collection. |
| [Error handling](error_handling.py) | Skip an empty shipping policy and inspect the recorded status and searchable entries for the remaining policies. |
| [Reader allowlist](allowed_hosts.py) | Install `beautifulsoup4`, `lancedb` and `pyarrow`. Only the documentation host is allowed. A temporary LanceDB directory holds the indexed page. |

## Serve the agents

Install `fastapi`, `uvicorn` and `sqlalchemy`. Start a local development server.

```bash
./cookbook/scripts/run_qdrant.sh
.venv/bin/python cookbook/11_knowledge/03_production/tenant_agent_os.py
```

Open [the configuration](http://127.0.0.1:7777/config) to find Support Agent,
Product Agent and the knowledge instances. Use [the API explorer](http://127.0.0.1:7777/docs)
to add sample content. Stop with Ctrl+C. The `agent_os_demo` collection
and `tmp/agent_os.db` persist between runs. If launching directly with Uvicorn,
use `uvicorn tenant_agent_os:app --factory --app-dir cookbook/11_knowledge/03_production --port 7777`.

Both tenant examples set `isolate_vector_search=True`. Searches match the
knowledge instance's name in `linked_to` metadata. Re-index older data if it
lacks that field. Authenticate callers and authorize access to each instance
in the application before exposing the service.
