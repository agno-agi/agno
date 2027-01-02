# Knowledge

AgentOS turns a `Knowledge` instance into an operational HTTP surface for
content management and semantic search. This lesson serves one local knowledge
base, shares it with an agent, and closes the full REST lifecycle rather than
stopping at application construction.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Serve one SQLite- and Chroma-backed knowledge base shared with an agent. |
| `rest_api_knowledge.py` | Upload, poll, list, search, delete, and verify knowledge content over HTTP. |
| `refresh.py` | Preview or refresh a managed site on a running AgentOS. |

## Prerequisites

Set `OPENAI_API_KEY`. The server uses `text-embedding-3-small` when it seeds and
uploads content, and its served agent uses OpenAI Responses `gpt-5.5`.
SQLite stores content metadata in `tmp/knowledge.db`; Chroma stores vectors
under `tmp/knowledge_chroma`.

## Run

Start the server:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/10_knowledge/basic.py
```

In another terminal, run the lifecycle client:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/10_knowledge/rest_api_knowledge.py
```

The client first verifies `/health` and `/config`, then uses only concrete
knowledge routes:

1. `POST /knowledge/content` accepts form data and returns `202`.
2. `GET /knowledge/content/{content_id}/status` reports background processing.
3. `GET /knowledge/content` lists the stored item in a `{data, meta}` envelope.
4. `POST /knowledge/search` searches the vector store with a JSON body.
5. `DELETE /knowledge/content/{content_id}` removes the item, and a final
   `GET /knowledge/content/{content_id}` returns `404`.

Because this AgentOS exposes exactly one knowledge base, `db_id` and
`knowledge_id` are optional on these calls. Applications serving multiple
knowledge bases must select one with those identifiers.

## Refresh a documentation site

Register a managed collection once. This example uses a direct PostgreSQL connection
with pgvector and the default embedder. Set `DATABASE_URL`, `DOCS_URL` and the
embedder's credentials on the server. Use the same registration for a
`WebsiteKnowledge` collection that reads a public HTTPS site.

```python
from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.os import AgentOS, QueueConfig

db = PostgresDb(db_url=environ["DATABASE_URL"])
docs = DocsKnowledge(name="Product docs", db=db, url=environ["DOCS_URL"])
app = AgentOS(db=db, knowledge=[docs], queue=QueueConfig(durable=True, db=db)).get_app()
```

AgentOS calls `await docs.asetup()` during startup. It creates or validates the
storage tables and indexes, even if the collection has no pages yet. Each
replica runs setup once per collection instance, including when several agents
share it. PostgreSQL locks coordinate first setup across replicas.

Startup also prepares `WebsiteKnowledge` and `Knowledge(page_store=...)`.
AgentOS discovers these collections on agents and teams, even when you omit
`AgentOS(knowledge=...)`. Ordinary and remote collections skip this step.

If a pending migration can repair an older catalog, AgentOS logs a warning
and starts. Run `POST /databases/all/migrate` to include separate Knowledge
catalogs. After migration, `DocsKnowledge` and `WebsiteKnowledge` retry setup
on the next read. For plain `Knowledge(page_store=...)`, call `setup()` or
`await asetup()` again, or restart AgentOS.

Other setup errors, including an unreachable database, stop startup. This
also applies to collections discovered on agents. If a custom lifespan already
prepared the collection, AgentOS reuses that setup for this startup. You can
remove a hook that only calls `asetup()`. To manage all database provisioning yourself,
pass `auto_provision_dbs=False`.

Startup never fetches, refreshes, reindexes or embeds pages. Check the published
count and preview the site before starting a refresh. Set `AGENTOS_URL` to the
running server for the Python client.

```sh
agno knowledge status
agno knowledge refresh --dry-run
python cookbook/05_agent_os/10_knowledge/refresh.py --dry-run
```

The Python client also exposes `await client.get_knowledge_status()` and
`await client.preview_knowledge_refresh(knowledge_id)`. Append `_sync` for
synchronous callers. These use `GET /knowledge/status` and
`POST /knowledge/refresh/preview`. Status lists collections with read access.
Preview requires the same grants as submission and returns counts without
starting a workflow. A matching path still needs a content check. Incomplete
discovery leaves potential removals unknown.

To publish content, run `agno knowledge refresh` or
`python cookbook/05_agent_os/10_knowledge/refresh.py`. The client accepts an optional
`KNOWLEDGE_ID` and uses `DEPLOYMENT_ID` as a retry key when set. Use a unique key
per promotion. For retries across replicas, use shared PostgreSQL run storage.
With SQLite and in-process execution, two replicas can start the same refresh.
New and changed pages use embeddings. Use `agno knowledge refresh --verify`
with read access to require at least one published page after the run.

### Control Plane and deployment clients

Read `GET /config` for `knowledge.knowledge_instances[].id` and caller-specific
`refresh_actions`. The ID differs from the storage namespace. With
`knowledge:read`, request `GET /knowledge/config?knowledge_id=...` for
`refresh.source`, `page_count`, `actions`, `active`, `last_attempt` and `last_success`.
Ordinary collections have no managed refresh actions. If managed collections use
different databases, set `AgentOS(db=...)` for shared run history. A single
catalog can also store the runs when no AgentOS database is set.

1. Send `POST /knowledge/refresh?knowledge_id=...` with an optional
   `Idempotency-Key` header. Omit the ID for one eligible collection. The JSON
   body is optional and accepts only `reason`, `force` and `reindex`. The two
   flags default to false. To verify publication with status after the run,
   include `require_read=true` in the query so AgentOS checks read access before
   it starts any billable work. A conflicting use of the same key returns 409.
2. Save the `run_id` in the 202 receipt. Poll `GET /knowledge/refresh/{run_id}`
   while the status is `PENDING` or `RUNNING`. Show `progress` while available.
   Require `COMPLETED` and a completed or unchanged report to pass a deployment.
   A partial refresh returns `ERROR` with counts and bounded failure details.
3. Use `POST /knowledge/refresh/{run_id}/cancel` to request cancellation.
   Already published pages stay committed. Disconnecting leaves the job running.

Grant a deployment account only `knowledge:<id>:refresh` to start incremental
refreshes and inspect or cancel its own runs. Operators with `knowledge:<id>:read`
can inspect all refreshes for that collection. Grant both scopes to let an
operator cancel anyone's refresh on that collection.

Grant `knowledge:<id>:force` and `knowledge:<id>:reindex` separately. Both
require refresh. Use `knowledge:refresh` and the other two-part scopes for
platform-wide grants. Admins have all actions. Keep unprotected servers local.

A durable queue can resume an unclaimed submission after restart. Each refresh
gets one execution attempt to avoid repeating paid work. Inspect interrupted
runs before resubmitting. If the server stops during an in-process refresh, the
run can stay `RUNNING`. Cancel cannot clear it, and the same key returns that
run. Confirm the original process has stopped, inspect the published pages,
then submit with a new key.
