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

Startup leaves the index alone. Run `agno knowledge refresh` or set
`AGENTOS_URL` to the running server and run
`python cookbook/05_agent_os/10_knowledge/refresh.py`. The client accepts an optional
`KNOWLEDGE_ID` and uses `DEPLOYMENT_ID` as a retry key when set. Use a unique key
per promotion. For retries across replicas, use shared PostgreSQL run storage.
With SQLite and in-process execution, two replicas can start the same refresh.
New and changed pages use embeddings.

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

If two names generate the same ID, pass a distinct `id=` to disambiguate
them, even across databases. AgentOS starts, logs the conflict and keeps
unaffected collections available in `/config`, routes and management tools.
Requests for a conflicting ID return HTTP 409. Agents can still search their
own collections. The same rules apply when a lifespan adds a collection
and calls `resync()`. Standalone `KnowledgeManagementTools` also excludes
conflicting IDs. Give each collection a unique ID before using it in a role.

```python
docs = DocsKnowledge(id="public-docs", name="Product docs", db=db, url=environ["DOCS_URL"])
```

IDs start with an ASCII letter or digit and allow up to 128 ASCII letters,
digits, dots, underscores or hyphens. When the name produces an unsafe
ID, such as `Docs (v2)`, AgentOS keeps the original catalog-derived ID.
Unnamed ordinary collections use the same fallback. With no usable name,
explicit ID or catalog, `Knowledge.id` is `None`.

### Upgrade an existing collection

Keep the original `name` of an ordinary collection, even if it was unnamed.
To give an unnamed collection a readable ID, use `Knowledge(id="manual", db=db)`.
Adding or changing `name` selects a different set of catalog rows. Reads by
ID, status and deletion now respect that boundary too. To access older rows,
open the collection with its original name and catalog.

Ordinary collections sharing a catalog table need distinct names. One may be
unnamed. Set `isolate_vector_search=True` on each collection sharing a vector
store to limit search to its own documents. Uploading the same file or URL
to two collections gives each copy its own content ID. This includes the
pages returned by a multi-page URL reader. Re-uploading preserves existing
IDs for rows still owned by that collection and user.

If an earlier upload overwrote another collection’s row, the catalog may
list the URL in one collection while search returns it in the other.
Re-uploading alone can leave those vectors in the wrong collection.
First re-ingest the missing copy. If search is still wrong, confirm you
can reload the source, then delete and re-upload just the affected URL
or site in the collection that kept the old row. This rebuilds its vectors
and gives that copy a new ID. Verify search in both collections.

If you add a catalog to a vector-only collection or replace its catalog,
restore the matching catalog rows or re-ingest into a fresh vector table.
Without those rows, Agno cannot verify ownership and re-ingesting into
the old table can duplicate search results.

When switching between the SDK and HTTP uploads, pass the same explicit
`name` for the URL. Their default names differ and can create separate rows.

Managed sites can share a display name on AgentOS routes when their IDs and
storage namespaces differ. Saved components still resolve knowledge by name
in the registry.

### Reuse an existing managed index

Managed sites use the URL to seed the default name and storage unless you
pass `id=`. A legacy ID such as `"agno docs"` still opens the original
storage. Agno generates a safe public ID for permissions.
To switch to an explicit public ID while retaining storage, read the existing
settings locally before building the replacement.

```python
old = DocsKnowledge(id="agno docs", db=db, url=environ["DOCS_URL"])
docs = DocsKnowledge(
    id="public-docs",
    name="Product docs",
    db=db,
    url=environ["DOCS_URL"],
    namespace=old.page_store.namespace,
    files_table=old.page_store.backend.table_name,
    vectors_table=old.vector_db.table_name,
)
```

Use `docs.id` in clients and grants that previously used the catalog hash.
An explicit public ID keeps managed refresh history across display name
changes. Changing the database, index or `index_version` starts a separate
history. Use a fresh idempotency key for the new target.

### Update an existing service account role

Changing the Python role declaration only affects newly seeded roles.
If the role already exists, replace the old catalog hash in its stored
grant through the admin API or run a one-time update after AgentOS binds
`authorization` to the deployment database. For the dedicated role above,
which has only one grant, use the following code.

```python
scopes = [f"knowledge:{docs.id}:refresh"]
authorization.set_role_scopes("docs-sync", scopes)
assert authorization.get_role_scopes("docs-sync") == scopes
```

`set_role_scopes` replaces the entire list. For a role with other grants or
denials, preserve them in the updated list. With an async database, await
`aset_role_scopes` and `aget_role_scopes`.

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
   flags default to false. A conflicting use of the same key returns 409.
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
