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
share it. PostgreSQL locks coordinate first setup across replicas. A setup
error stops startup and identifies the collection in the logs.

This also applies to `WebsiteKnowledge` and `Knowledge(page_store=...)`.
Ordinary and remote collections skip this step. If a custom lifespan already
prepared the collection, AgentOS reuses that setup for this startup. You can
remove a hook that only calls `asetup()`. To manage all database provisioning yourself,
pass `auto_provision_dbs=False`.

Startup never fetches, refreshes, reindexes or embeds pages.
Check the published count and preview the site
before starting a refresh. Set `AGENTOS_URL` for the Python client.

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

Run `agno knowledge refresh` or set
`AGENTOS_URL` to the running server and run
`python cookbook/05_agent_os/10_knowledge/refresh.py`. The client accepts an optional
`KNOWLEDGE_ID` and uses `DEPLOYMENT_ID` as a retry key when set. Use a unique key
per promotion. For retries across replicas, use shared PostgreSQL run storage.
With SQLite and in-process execution, two replicas can start the same refresh.
New and changed pages use embeddings. Use `agno knowledge refresh --verify`
with read access to require at least one published page after the run.

### Give a service account access to one collection

Use `docs.id` when declaring the role, before creating AgentOS. Reading the ID
requires no database connection or network request.

```python
from agno.os.authz import Authorization, Role, ServiceAccount

docs_sync = Role("docs-sync", scopes=[f"knowledge:{docs.id}:refresh"])
worker = ServiceAccount("docs-sync-worker", role=docs_sync)
authorization = Authorization(roles=[docs_sync], service_accounts=[worker])
```

Include these declarations in your server's authorization configuration.
The worker can refresh this collection and inspect or cancel its own runs.

### Choose a collection ID

`Knowledge`, `DocsKnowledge` and `WebsiteKnowledge` generate IDs from names
just like agents, teams and workflows. Both `Product docs` and `PRODUCT_DOCS`
become `product-docs`. AgentOS publishes that ID in `/config`. Use
`agno knowledge refresh product-docs` or pass `knowledge_id=docs.id` to the
Python client.

If generated IDs collide, AgentOS rejects the configuration, even across
databases. Pass a distinct `id=` to disambiguate a collection or keep its ID
across renames. Also pass an ID if the generated value is unsuitable for a
permission scope. IDs must start with an ASCII letter or digit and contain
up to 128 ASCII letters, digits, dots, underscores or hyphens.

```python
docs = DocsKnowledge(id="public-docs", name="Product docs", db=db, url=environ["DOCS_URL"])
```

Ordinary collections in the same catalog table still need distinct names
because their content is grouped by name. Managed sites can share a display
name for AgentOS routes when their IDs and storage namespaces differ.
If you load saved components through the registry, keep names unique there
because saved components resolve knowledge by name.

Without a name or ID, managed sites use a URL-based default name and
ordinary collections retain their database-derived ID.

For managed sites, the URL seeds the default storage namespace and vector table
unless you pass `id=`. An explicit ID also seeds those storage defaults. When
reusing an index, keep its existing settings or specify `namespace`, `files_table`
and `vectors_table` directly. Changing the collection ID requires updating grants
and starts a separate refresh history. This includes upgrading from the
previous generated IDs based on the name, database ID and table.

If you previously used `docs.id` to locate page storage, use
`docs.page_store.namespace` and `docs.vector_db.table_name` for those settings.
Existing explicit IDs now also identify the collection in AgentOS. With an
explicit ID, a display name change keeps managed refresh history. Moving to
a different database ID or changing index tables starts a separate history
and prevents old queued refreshes from writing to the new index.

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
