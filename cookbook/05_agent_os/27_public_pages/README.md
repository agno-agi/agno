# Public documentation pages

## Normalize one page locally

Run this from the repository root in an active virtual environment. The
default command transforms a sample in memory without a database or model key.

```bash
uv pip install -e libs/agno
python cookbook/05_agent_os/27_public_pages/documentation_markdown.py
```

Compare the heading with the HTML code block. The heading reads
`Research & development`, while the code keeps the literal `&amp;`.
The [sync example](#documentation-markdown) applies the same transform to
a documentation site and makes paid embedding requests.

## Try the local servers

From the Agno repository root, activate the demo environment. Run one server
at a time and stop it with Ctrl+C. The five servers listed below bind to loopback.
For a module launch with Uvicorn, select the module's `app` with `--factory`.
Start each lesson from a fresh shell to avoid carrying authentication settings
from the Control Plane demo into the other lessons.
These examples accept anonymous input, so use sample data only. Even a local
server can send data to a provider or accept requests from other local clients.

Set `PAGE_DEMO_DB_URL` explicitly to a dedicated PostgreSQL database for
`public_control_plane.py`, `public_team.py`, `public_feedback.py` and
`browser_origins.py`. The first also needs the Control Plane verification key.
Use `--check` on any of these four or `mcp_domain.py` to build its app without
serving or calling a model. It checks configuration, leaving database reachability
and token verification to the running service. Set `OPENAI_API_KEY` for model
requests, which can incur charges.

## Public chat with Control Plane access

`public_control_plane.py` combines `authorization=True` with `PublicSurface` on
one runtime URL. Configure the Control Plane's RS256 public key in
`JWT_VERIFICATION_KEY` (or use `JWT_JWKS_FILE`) before starting it:

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_control_plane.py --check
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_control_plane.py
```

Check discovery and a protected route in a second terminal. Without a token,
expect Support in the roster and HTTP 401 for the configuration.

```sh
curl -fsS http://127.0.0.1:7777/agents
curl -i http://127.0.0.1:7777/config
```

Anonymous clients retain the selected chat routes, compact roster and public
limits. Anonymous `/info` reports the authentication mode and counts only selected
public components. Verified JWT callers receive the full runtime counts. Discovery
keeps the same response fields so the Control Plane can connect.
JWT callers get the normal REST API only after signature and endpoint permission
checks; their responses are private and non-cacheable. Invalid credentials are
rejected, including on anonymous routes. Public chat does not need
`excluded_route_paths`: in mixed mode those exclusions do not bypass credential
verification on selected public routes. Excluding a management route skips JWT
verification, so the public layer returns 404 even with an admin JWT.

Workflow WebSockets authenticate through their existing message-based protocol.
Public upgrades use the `socket` quota (30/client/minute, 120/global/minute,
500/client/day and 5,000/global/day). Each worker admits at most 32 connections
awaiting authentication. Clients must authenticate within 10 seconds; five failed
authentication attempts close the connection. Authentication releases pending
capacity, and ordinary authenticated connections have no authentication deadline.
MCP always keeps its explicit tool catalog and public admission limits, even for
admin JWTs. Use `mcp_auth` if MCP itself requires OAuth authentication. Use a verified administrator JWT for management routes.
Mounted runtimes apply JWT and service-account permissions to the route within
AgentOS, independent of the mount prefix, including without a public surface.
Without `authorization=True`, the public surface continues to close management
routes and WebSockets.

## Limit writes across chat and MCP

[public_feedback.py](public_feedback.py) gives an Agent and a native MCP server
the same `submit_feedback` tool. It validates the message, charges one unit of
`feedback`, then appends one line to a new `feedback-<id>.jsonl` file in the current directory.
Startup prints the filename for that process.
Use sample messages only. The file persists after shutdown. Replicas that use the same PostgreSQL database
and `PublicSurface.namespace` share counters. Choose a different namespace to
isolate another application.

Start with an empty PostgreSQL database and the demo environment. Only chat
needs an OpenAI key. You can test MCP without a model call.

```sh
export PAGE_DEMO_DB_URL=postgresql+psycopg://ai:ai@localhost:5532/page_demo
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_feedback.py
```

In another terminal, run this command three times in one minute from the same
client. The first two submissions write a line each. The third returns the
number of seconds to wait.

```sh
curl -sS http://127.0.0.1:7777/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-03-26' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"submit_feedback","arguments":{"message":"The setup link is broken."}}}'
```

The helpers and their return type are exported from `agno.os.public`.

```python
def consume_public_limit(bucket: str, *, cost: int = 1) -> Admission: ...
async def aconsume_public_limit(bucket: str, *, cost: int = 1) -> Admission: ...
```

In an async tool, use `decision = await aconsume_public_limit("feedback")`.
Check `decision.allowed` before writing. A quota denial has
`reason="rate_limited"` and a positive `retry_after` in seconds. The tool
chooses how to report it. PostgreSQL checks global and per-client limits
atomically. The application write is separate and a failed write gets no refund.

AgentOS automatically charges `run` for Agent and Team runs and `mcp` for MCP
POSTs. Only a tool that explicitly calls a helper charges its requested bucket.
Each call consumes the specified cost once, even when several tools run in a
single chat. Use a configured bucket and an integer cost from 1 to 100.
The default `feedback` limits are 3 per client and 30 globally per minute,
10 per client and 500 globally per day. This demo overrides them with minute
limits of 2 per client and 30 globally, with no daily limits.

Both helpers reuse the identity resolved at admission from the peer address or
your trusted `PublicSurface.client_id` callback. Unresolved clients share the
`"unknown"` quota. Never take the identity from model arguments.

The helpers work during admitted HTTP runs, including streaming, supported
worker threads, service-account runs subject to public admission, and public
MCP tool calls even with a verified JWT.

They raise `NotPublicRequestError` when the caller was never admitted as public.
This includes JWT REST requests, interfaces such as Slack, internal scheduler
calls, WebSockets and standalone SDK calls. Work that outlives its public request
raises a plain `RuntimeError`. Consume quota before queuing background work.

To let signed-in users write without a public quota, catch only
`NotPublicRequestError` and check for a user. Catching `RuntimeError` would let
an anonymous client skip its quota by disconnecting.

```python
@tool
def submit_feedback(run_context: RunContext, message: str) -> ToolResult:
    """Save a reader's feedback for review."""
    try:
        decision = consume_public_limit("feedback")
    except NotPublicRequestError:
        if not run_context.user_id:
            raise
        decision = Admission(allowed=True)
    ...
```

An unprepared limiter, invalid arguments, timeouts and database failures raise
exceptions. Stop the write on any error. Keep any development opt-out explicit
in your application.

## Run a private workflow from a deployment hook

In `public_control_plane.py`, visitors can chat with Support. A deployment hook
can run `check-docs` even though the workflow is absent from `PublicSurface`.
Use an administrator JWT in `ADMIN_JWT` to create the service account once.
The API returns the token only when you create the account. This example uses
`jq` to capture it in `CHECK_DOCS_TOKEN`. Store it in your deployment's secret
store.

```sh
CHECK_DOCS_TOKEN=$(curl -fsS http://localhost:7777/service-accounts \
  -H "Authorization: Bearer $ADMIN_JWT" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "check-docs",
    "scopes": [
      {"scope": "workflows:check-docs:run"},
      {"scope": "workflows:check-docs:read"}
    ]
  }' | jq -er '.token')
```

The hook uses `workflows:check-docs:run` to start a check. Each page needs a
`path`. The workflow reports pages with a missing or empty `title`.

```sh
curl -fsS http://localhost:7777/workflows/check-docs/runs \
  -H "Authorization: Bearer $CHECK_DOCS_TOKEN" \
  -F 'message={"pages":[{"path":"/start","title":"Start"},{"path":"/api"}]}' \
  -F stream=false
```

The result lists `/api` as missing a title. To poll a background run, also send
`-F background=true` and use the returned IDs with the same credential at
`GET /workflows/check-docs/runs/{run_id}?session_id={session_id}`.

The `workflows:check-docs:read` scope lets the service account poll its own
runs with or without `PublicSurface`. For agents and teams the GET route
requires read and the run handler also checks run permission. Grant both
on the named agent or team to poll a private run.

With `PublicSurface`, service accounts need scopes naming each private
component or administrator access. Default grants such as `workflows:run`
and wildcards such as `workflows:*:run` only cover selected workflows.
This rule also applies when a service account starts, continues or reconnects
to a workflow over `/workflows/ws`.

On HTTP, service accounts can start and poll private runs. Private cancellation
routes stay closed. HTTP run requests keep the public input, output and quota
limits. WebSockets use the connection limits described above. AgentOS checks
the database each time it authenticates a service account so replicas see
revocations on the next authentication.

Existing `PublicSurface(workflows=[...])` selections still require a verified
credential. They can also be used with the OS security key.

### Migrating mounted AgentOS apps

A mounted AgentOS now checks service account credentials against its own
database and the route permissions inside the mount. If the parent also
authenticates requests, both apps must recognize the same token. Use a shared
service account store in that configuration. A token known only to the parent
fails at the child, and a child-only token fails at the parent before the
request reaches the mount. Both cases return HTTP 401. A recognized token
without the required child route permissions returns HTTP 403.

## Page storage and retrieval

`public_pages.py` uses one PostgreSQL database for the Knowledge catalog, quota-bounded FileSystem, vectors, sessions, durable jobs and shared public request counters. It demonstrates application-owned retrieval through an explicit callable dependency, explicit search/read/grep tools, native MCP and a typed protected sync workflow.

The `docs_context` dependency is an async function that receives `run_input`, calls the application's `search_docs` function and returns evidence. Agno awaits it before pre-hooks and prompt construction. The application chooses the query and places the result through `{docs_context}` in its instructions. `add_dependencies_to_context` already defaults to `False`; it stays unset so dependencies are not additionally appended to the user message. Callables can also request `session` for previous-turn retrieval policy, plus `agent` and `run_context`.

Dependency resolution keeps its existing lifecycle: a successful value is reused on a model retry, while a fresh ordinary run resolves the configured callable again. It does not emit pre-hook events. On continuation, `run_input` refers to the original stored input (or `None` if it was not stored), not additional continuation instructions. Use a pre-hook when retrieval must run after another hook changes the input or when hook lifecycle events are needed. This cookbook change does not change the separate Docs Agent application's pre-hook or retrieval policy.

## Setup

Use the repository demo environment with `agno[os,mcp,pages]` and `openai` installed. Start `./cookbook/scripts/run_pgvector.sh` and create a separate `page_demo` database. Its user needs permission to create the vector extension, tables and indexes. Use a direct PostgreSQL connection for advisory locks.

The default full Agno index can make many paid requests. For a first run,
set `PAGE_DEMO_INDEX_URL` to a small public HTTPS index you control.
A sync updates this namespace and can remove pages missing from the source.
Use a fresh development database, a private `PAGE_DEMO_SYNC_TOKEN` in both
operator terminals, and `OPENAI_API_KEY` for embeddings and chat. Protect
these credentials from public clients.

```sh
export PAGE_DEMO_DB_URL=postgresql+psycopg://ai:ai@localhost:5532/page_demo
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_pages.py sync
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_pages.py chat
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_pages.py serve
```

Run one command at a time. Inspect the JSON report before starting chat. A partial sync exits with an error and skips the read examples. Stop the server with Ctrl+C. Discovery and redirects stay on the configured public HTTPS origin; private destinations are rejected. The store allows 4 MiB per file and 256 MiB per namespace. Call `setup`/`asetup` during trusted startup.

In another terminal:

```sh
curl http://localhost:7777/readyz
curl http://localhost:7777/agents
curl http://localhost:7777/mcp/server-card
curl -N http://localhost:7777/agents/docs/runs -F 'message=What is an agent?' -F stream=true
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_pages.py mcp-client
curl http://localhost:7777/workflows/sync-docs/runs \
  -H "Authorization: Bearer $PAGE_DEMO_SYNC_TOKEN" \
  -F 'message={"reason":"manual"}' -F stream=false -F background=true
```

The background trigger returns run/session IDs. Poll `/workflows/sync-docs/runs/<run_id>?session_id=<session_id>` with the same bearer credential until completion. Execution and polling use the durable Agno queue.

An application can validate discovery before any page fetching, embedding, publication or pruning. Both sync methods accept an optional keyword-only `validate_discovery` callback. It receives the discovered count and current published count for this namespace under the writer lock. Keep it fast and synchronous; return `None` to accept or raise `ValueError` to abort. The async method runs it in the existing worker. For example, the following caller-owned policy rejects an unexpectedly shortened index:

```python
def validate_index(discovered: int, published: int) -> None:
    if published and discovered < published // 2:
        raise ValueError("Index unexpectedly shrank; verify the source before continuing")


await knowledge.async_sync_pages(url=index_url, validate_discovery=validate_index)
```

An application may bind an explicit override into its callback. Acceptance still requires the existing discovery and processing checks before pruning; the callback cannot turn empty discovery or partial processing into a successful reconciliation. Without a callback, the framework applies no shrink threshold. Validation adds one namespace-scoped catalog count only on sync, not on query traffic.

A sync with any failed page reports `status="partial"`; the other pages are published and searchable, and pruning waits for a clean run. `SyncReport.failed` is the full count and `failed_paths` names up to 20 of those pages (for example `("/guides/setup.md",)`), so an application can show which pages to check or decide how many failures it tolerates. Each failure is also logged with its path and underlying cause (for example `SyncFailed: sync_failed <- ConnectError: [Errno 104] Connection reset by peer`). A later sync retries failed pages along with any changed ones.

A listed page that redirects to another host, to a section of another page (`/guide#setup`) or to a URL that isn't Markdown is an alias, not a page of the source: it is skipped rather than failed, so it doesn't make the run `partial`. `SyncReport.skipped` counts them and `skipped_paths` names up to 20; each is logged with its target. An alias stored by an earlier sync is pruned. A page that moved to another `.md` URL on the same site is followed and stored under its listed path. A listed `.md` page answered with HTML is a failed page (logged as `PageNotMarkdown`), never stored as text.

Page and index fetches retry transient failures (connection resets, dropped connections, timeouts, 429 and 5xx responses) up to five attempts with jittered exponential backoff of roughly 0.5, 1, 2 and 4 seconds, honoring a `Retry-After` header up to 10 seconds. Each attempt has its own timeout (5 seconds to connect, including the TLS handshake, and 10 seconds overall), so a stalled connection is abandoned and retried instead of consuming the whole fetch. Retries never extend past each fetch's 30-second deadline. Other 4xx responses, foreign index redirects, oversized pages and cancellation fail without retrying.

## Explicit retrieval and customization

`attach_docs_context` calls the same `search_docs` exposed to the model and places its bounded JSON in `{docs_context}` before the first model call. The example owns its instructions and evidence formatting; customize that hook for query alternatives or full-page rendering. No Knowledge object is attached to the Agent. The model can use the three explicitly named tools. Follow-up suggestions use a separately configured model after the answer.

Reads return `revision` and `next_offset`; preserve both for consistent Unicode-safe continuation. Literal grep reports incomplete scans. Search failures produce safe error codes. Source metadata/text/vectors publish atomically and failed refreshes keep the prior revision available.

`search_pages` and `asearch_pages` accept the keyword-only `max_output_bytes` option, defaulting to 24,000 with an allowed integer range of 24,000–32,000. It bounds the UTF-8 serialized search result, including framework metadata; ranking and query limits stay the same. An adapter that removes framework fields can explicitly request `await knowledge.asearch_pages(query, max_output_bytes=32_000)` before applying its own smaller output limit. The tools in this example return the framework JSON directly, so they keep the default. This option does not change read/list/grep limits or add a model-controlled tool parameter. More retained evidence can increase rendering work and model tokens; the allowance is not a latency optimization.

## Optional search tuning

`PgVector(vector_index=HNSW(ef_search=200))` controls the HNSW search breadth used
by page search. Page search honors the existing HNSW setting; it has no separate
`ef_search` override. Lower search breadth can retain fewer vector candidates and
change retrieved evidence. The SQL candidate limit alone does not guarantee that
many approximate-nearest-neighbor results.

`Knowledge(page_search=PageSearchConfig(...))` supplies typed, transaction-local
PostgreSQL planner options. Unset scan preferences, parallel costs, scan thresholds
and worker counts inherit the database configuration. The default
`plan_cache_mode="force_custom_plan"` lets parameterized searches use the
namespace-specific partial HNSW index; set it to `None` to inherit the database
setting. Parallel alternative queries use zero PostgreSQL parallel workers to
bound nested parallelism. They reuse existing pooled connections; cold optional
queries can run on the parent's snapshot instead of opening another connection.

The example keeps `HNSW(ef_search=200)` explicit and omits `page_search`, using
the framework defaults described above. No planner-cost or scan-preference
overrides are needed to run it. Applications can optionally supply
`PageSearchConfig` to tune index preference, parallel costs, scan thresholds and
worker counts after measuring their own corpus and load. Docs Agent's deployment
tuning belongs in that application's configuration.
`min_parallel_table_scan_size` uses PostgreSQL blocks, normally 8 KiB. The typed
configuration accepts no arbitrary SQL or deadline overrides.

## Addresses, authentication and limits

`PAGE_DEMO_SERVER_URL` sets the MCP client's destination, defaulting to `http://localhost:7777`. `PAGE_DEMO_MCP_URL` optionally sets the existing explicit MCP card URL; otherwise native request-derived discovery applies. For a proxy prefix, configure the mount or ASGI root path consistently. Add the deployed host to MCP allowed hosts and the browser origin to CORS.

For a deployment hook, [issue a named credential for a declared service account](../07_security/README.md#credentials-for-declared-service-accounts). Register the private workflow on AgentOS and leave it out of the public selection.

Visitors can use the selected Agent and native MCP. Sessions and configuration stay private. Workflow trigger/status require verified bearer credentials even while chat is anonymous. Scoped service accounts require the workflow run/read permissions and cannot use internal-service exemptions. `PAGE_DEMO_SYNC_TOKEN` configures the existing internal-service principal for a trusted deployment hook; keep it out of browsers and MCP clients.

For custom functions such as this example's MCP tools, use `MCPConfig(tools=[...], stateless=True)`. Both default and lifecycle tools are disabled by default, including when exposing agents, teams or workflows. Keep these defaults: the public surface does not allow the built-in `continue_run` and `cancel_run` tools.

Public chat defaults to 10 requests/client/minute, 50 globally/minute, 80/client/day and 3,000 globally/day. Cancel and MCP use separate shared buckets. PostgreSQL counters use the stable AgentOS ID across replicas. Default identity ignores arbitrary forwarded headers; customize `PublicSurface.client_id` only for an edge-overwritten trusted header. Request bodies, output, duration and concurrency are bounded; uploads are disabled here. CORS includes admission failures and readiness checks table preparation.

Successful non-SSE responses are buffered up to `PublicSurface.max_output_bytes` (1 MiB by default) before sending headers. Overflow returns a complete `503` JSON response with `error.code="output_limit"`. The limit applies to the entire serialized response, including any attached input or run metadata, not just the model's answer. Accepted response headers and body are preserved; SSE retains its existing streaming behavior.

In-process cancellation alone does not guarantee delivery across replicas; configure an existing shared cancellation backend when needed. Queues, source synchronization and public counters use PostgreSQL.

## Compatibility

Page result types and errors live in `agno.knowledge.page.types` and are re-exported from `agno.knowledge.page`, so imports such as `from agno.knowledge.page import Page, SearchResult` remain unchanged. Importing these types does not load the private discovery/coordinator modules or their PostgreSQL/vector dependencies. The chunking strategy remains in `agno.knowledge.chunking.page`.

All `Knowledge` constructor arguments are keyword-only. `content_db` is preferred;
`contents_db` remains a supported keyword and read/write alias without warnings.
Both names share the existing dataclass field; serialization and
`dataclasses.replace(..., contents_db=...)` retain its legacy spelling. Distinct
objects supplied under both keywords are rejected. Positional constructor calls
must be updated to use keyword arguments. Other Knowledge configurations retain
their behavior.
Page storage supports synchronous PostgreSQL adapters in one logical database;
custom embedders must enforce a timeout or use the supported OpenAI embedder.

Startup validates an already-initialized schema and namespace without waiting for
the long-running sync writer lock. First setup and required schema changes remain
serialized and must finish validation before the instance becomes ready.

Page-mode `search`/`asearch` and `retrieve`/`aretrieve` return revision-checked ranked chunks as Documents without expanding pages. Filters are unsupported; the configured corpus is shared among readers. Existing KnowledgeProtocol signatures and the ordinary `search_knowledge_base` tool remain. Applications needing completeness flags should consume `search_pages` directly. No new Agent/Team context machinery or Message retention alias is introduced.

Public non-streaming Agent failures use a safe `503 run_failed` JSON response,
matching the safe error behavior of streaming Agent runs. Successful responses
retain their content. Authenticated sync operators retain workflow diagnostics.

Actual execution evidence is in [TEST_LOG.md](TEST_LOG.md).

`FileSystem(db=db)` and `PgVector(db=db)` borrow the configured database engine.
Use `FileSystem(backend=...)` for an explicit filesystem backend; Knowledge's
content database, page store and vector store remain independently configured.

`public_team.py` shows `PublicSurface(teams=[team])`: only the selected Team's
reduced roster, run and cancel routes are public. Member routes remain private.
Use the same database prerequisites and `OPENAI_API_KEY`, then run:

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_team.py
```

From another terminal, compare the selected roster with the private member
route. Expect `support` in the first response and HTTP 404 in the second.

```sh
curl -fsS http://127.0.0.1:7777/teams
curl -i http://127.0.0.1:7777/agents/researcher
```

Successful public Team runs retain native member tool results, including member
failure details when the leader recovers. Failed top-level runs use the same
sanitized errors and output bounds as public Agents.

### Read-only page commands

`PageFileSystem(knowledge=knowledge)` provides explicit `run_command` and
`arun_command` methods for `ls`, `tree`, `find`, `cat`, `head`, `tail`, `wc`,
`rg` and `grep`. Install `agno[pages]`; regex is optional outside this adapter.
Use the same `PAGE_DEMO_DB_URL` used by `public_pages.py sync` and keep the
two files together. Storage setup can prepare database tables. The first two
commands use no language model. Choose an actual path from the listing for
`cat`. The last command sends page content to the model and can incur charges.

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_filesystem.py 'ls /'
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_filesystem.py 'cat /introduction'
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_filesystem.py --ask 'How do I create an agent with tools?'
```

Commands cannot execute processes, expand shell expressions or write files.
Direct reads use the requested page; directory listings fetch scoped metadata;
literal grep uses bounded Knowledge scans. Cache bodies belong to one adapter
instance and remain subject to publication checks. Command workers retain their
capacity through cancellation until work exits. Output defaults to 30,000
characters plus a continuation notice. Constructor limits also bound regex time,
command lifetime, cache bytes/entries, command read volume and catalog entries.
An unavailable publication raises `PageError`; the application owns its wording.

Expose a command tool explicitly with `tools()`. Agno selects its sync or async
implementation for the run, and page errors become readable tool results:

```python
knowledge.setup()  # Once during application startup.
page_files = PageFileSystem(knowledge=knowledge)
agent = Agent(tools=[page_files.tools()])
```

Customize the model-visible name and description without a wrapper:

```python
agent = Agent(tools=[page_files.tools(
    tool_name="query_docs_filesystem",
    description="Read or search the published docs using ls, cat or rg.",
)])
```

Direct `run_command`/`arun_command` calls still raise `PageError`. Applications
can retain custom wrappers for their own error wording or tracing. Creating the
toolkit does not initialize storage, retrieve context or add prompt instructions.
`get_corpus`/`aget_corpus` expose command-local metadata snapshots for offline
evaluation; subsequent mapping reads are synchronous.

### Complete pages and Markdown transforms

Use `read_full_page` or `aread_full_page` when an application needs a whole page
rather than a paginated tool response:

```python
body = await knowledge.aread_full_page(
    hit.path, revision=hit.revision, max_chars=24_000, timeout=2.0
)
if body is None:
    body = hit.content  # The page did not fit; keep the retrieved excerpt.
```

Both methods return `str | None`. An empty page returns `""`; `None` means the
page exceeds `max_chars`, or the caller supplied zero to skip storage. Limits
count Unicode code points, and a single bounded SQL read returns the text without
JSON clipping or continuation round trips. Missing and changed pages raise
`PageNotFound` and `PageChanged`; unavailable storage or an expired deadline raises
`PageError`. The revision check happens before the oversize result. Invalid size
or timeout arguments raise `ValueError`; `max_chars` accepts integers from zero
through 2,147,483,647, the PostgreSQL substring length limit. With no revision,
the read returns the publication visible in its read-only snapshot.

The timeout covers the complete read, and worker capacity remains occupied until
cleanup finishes after timeout or async cancellation. Both full-page variants
share the eight-slot page-read worker pool with the existing async page APIs.
When all slots are occupied, calls raise `PageError` immediately rather than
waiting for a slot. Applications still choose an overall deadline and excerpt
policy when expanding several search results.
Call these APIs from application code with explicit budgets; tool responses need
their own serialized output limit.

`full_page.py` demonstrates both variants against the published demo corpus:

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/full_page.py /introduction
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/full_page.py /introduction --sync
```

The shared `agno.utils.markdown.advance_code_fence` utility tracks delimiter type,
opening length and opening text. Both the page chunker and application transforms
can use it to preserve nested code examples. `full_page.py` includes an HTML-entity
normalizer that leaves code unchanged; run it without a database or provider key:

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/full_page.py --normalize example.md
```

Component-specific MDX transformations, prompt rendering, citations and query
alternatives remain application-owned.


### Documentation Markdown

`DocumentationMarkdown` imports from `agno.knowledge.page` and is a callable for
`Knowledge.sync_pages(..., transform=...)` and `async_sync_pages`. Its default
`markdown` profile returns text verbatim. The [local example](#normalize-one-page-locally)
uses the `fumadocs` profile. To apply it to a live site, start a disposable
pgvector database using `./cookbook/scripts/run_pgvector.sh` and set
`OPENAI_API_KEY`. This command writes to the local `ai` database and can
incur charges for every page it discovers.

```sh
uv pip install -e 'libs/agno[postgres,pgvector]' openai
python cookbook/05_agent_os/27_public_pages/documentation_markdown.py sync
```

The script prints the sync report. On success it also prints part of a stored
page and its chunk count. It exits early if the sync is incomplete.

Nested indexes (`/_llms/...` or `.../llms.txt`) are followed breadth-first,
so each is reached at its shallowest depth. Index links to files that cannot be
pages (OpenAPI specs, data, media, archives such as `.json`, `.yaml`, `.png`) are
skipped wherever they point. `incomplete_discovery` in the report means nested
indexes exceeded the discovery bounds or a page link could not be followed, not
a failed page.

- `fumadocs` converts whole-line components and the leading Documentation Index
  preamble, then decodes serializer escapes/entities outside fences. This includes
  inline code, preserving the existing documentation application's behavior.
- `mintlify` handles the shared steps/tabs/callouts/cards/fields/media vocabulary
  and preamble, keeping escapes and entities unless `unescape_serializer=True`.
- Both site profiles drop top-level MDX `import`/`export` statements, such as the
  component definitions Mintlify inlines into page Markdown. A statement must
  start a block, statements inside fences are kept, and one that never closes is
  kept. Use `strip_esm=False` to keep them all.
- `component_aliases={"Aside": "Warning"}` selects a built-in rendering.
  `component_renderers={"Panel": renderer}` overrides a component with a trusted
  Python callback receiving literal attributes and normalized inner Markdown.
  No JSX expressions, imports or JavaScript execute. Unknown wrappers keep text.

This deliberately supports a bounded component vocabulary, not arbitrary MDX
execution. Inline components and multiline attributes are not evaluated. Escaped
HTML examples can become component text after decoding; apply the transform once
to source, not repeatedly to already normalized pages. Use
`unescape_serializer=False` for literal authored Markdown. Code fences preserve
content and relative indentation. Site profiles reject empty pages and emit a
final LF; the default profile leaves even empty input unchanged.

No reader or index changes automatically on upgrade. Compare normalized bytes and
chunks before adopting a profile on an existing corpus. Keep the same
`index_version` only for byte-compatible extraction; bump it for intentional
normalization changes and rerun retrieval evaluations before release.


### Native sync and function progress

`Knowledge.stream_sync_pages(...)` and `astream_sync_pages(...)` accept the
normal sync arguments and yield typed `PageSyncProgress` snapshots followed by
one final `SyncReport`. Errors propagate; a partial report stays partial.
Snapshots carry absolute discovery/processed/update/delete/failure/uncertain
counts. At most 32 pending observer updates are retained, so a slow consumer may
skip intermediate snapshots without losing the terminal report. The same bounded
sync worker pool owns the operation. Close the iterator when stopping early:
`contextlib.closing` for the sync one, and for the async one `contextlib.aclosing`
(Python 3.10+) or `await stream.aclose()` in a `finally`. Closing requests
cancellation, and capacity remains held until worker cleanup.

For callback consumers, `sync_pages`/`async_sync_pages` accept a synchronous
`on_progress(PageSyncProgress)` observer. A failing observer is logged and disabled
without failing publication. Keep observer work short. Intentional index-shrink
validation still belongs in `validate_discovery` and retains its failure semantics.

A function executor can yield `StepProgress(content=..., data=...)` followed by
its normal `StepOutput`. When the run streams events (`stream=True,
stream_events=True`, which the AgentOS workflow route uses), Agno emits native
`StepProgressEvent` values under the existing workflow run ID and step ID, with a
one-based retry attempt; a retried step reports its progress again with the next
attempt number. Progress never enters final function output and creates
no synthetic AgentRun or executor history. Non-streaming execution ignores it.
Existing step/workflow completion, failure and cancellation remain authoritative.

The `sync-docs` workflow in `public_pages.py` uses this. Its function step consumes
`astream_sync_pages`, yields one `StepProgress` per snapshot with a readable
`content` and the full snapshot in `data`, then one `StepOutput` holding the
`SyncReport`; a `partial` report marks the step unsuccessful. AgentOS streams the
events over its existing workflow REST/SSE route, and the existing
`AgentOSClient.run_workflow_stream()` parses them into `StepProgressEvent`.
AgentOS stores the events of every run it serves, and a sync emits roughly one
progress event per page, so the workflow sets
`events_to_skip=[WorkflowRunEvent.step_progress]`: progress is streamed live and
left out of the saved run, which keeps the report.

One server does everything, on port 7777. Anonymous users can chat, search and read
documentation. They cannot start a sync: the workflow trigger requires the bearer
token in `PAGE_DEMO_SYNC_TOKEN`, as described under Setup. A trusted operator who
holds it watches a sync from a second terminal.

Terminal 1, with the Setup environment exported:

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/public_pages.py serve
```

Terminal 2:

```sh
export PAGE_DEMO_SYNC_TOKEN=...   # the same value the server was started with
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_sync_progress.py
```

`page_sync_progress.py` prints each `StepProgressEvent.content` as it arrives and
then the final report:

```text
Waiting to synchronize pages
Discovered 2 pages
Processed 1 of 2 pages (1 updated, 0 failed)
Processed 2 of 2 pages (2 updated, 0 failed)
Pruned 0 stale pages
{
  "schema_version": 1,
  "status": "completed",
  ...
}
```

The `Pruned` line appears only when discovery was complete and no page failed. It
is printed once when pruning starts and again after each stale page is removed.

It exits 1 when the workflow errors or is cancelled, when no progress or no report
arrives, and when the report is `partial`, and exits 2 without calling the server
when `PAGE_DEMO_SYNC_TOKEN` is unset.

Cancelling the run through AgentOS (`POST /workflows/sync-docs/runs/{run_id}/cancel`,
or `AgentOSClient.cancel_workflow_run`) stops the synchronization. The cancel is
observed at the step's next progress snapshot; the step's stream is then closed,
which cancels the page worker's budget, the worker stops before its next page, the
writer lock is released and the run is stored as cancelled. No progress is delivered
after the cancel and nothing is pruned. The window is cooperative: a snapshot reports
a page that has just been published, so that page and any page already in progress
complete their own transactions first. Against a three-page source, one and then two
pages completed after the cancel request; on a large index that tail is negligible.

`--reindex` re-embeds unchanged pages too. `PAGE_DEMO_SERVER_URL` overrides
`http://127.0.0.1:7777`. The token is sent only in the `Authorization` header and
is never printed. The page source is always the server's `PAGE_DEMO_INDEX_URL`; the
client sends the typed request and cannot choose a source.

MCP delivery of step progress, and Control Plane or AG-UI rendering of
`StepProgress`, are separate consumers and are not part of this example. SSE
transport keepalives remain separate from page milestones.

## Dedicated MCP hostname

Run this example without PostgreSQL or model credentials.

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/mcp_domain.py
```

In another terminal, inspect the redirect and compare the two server cards.
The requests stay on loopback even when you supply a different Host header.
Look for the single `documentation_home` tool in the final response.

```sh
curl -i -H 'Host: mcp.example.com' http://127.0.0.1:8000/
curl -fsS -H 'Host: mcp.example.com' http://127.0.0.1:8000/server-card
curl -fsS http://127.0.0.1:8000/mcp/server-card
curl -fsS http://127.0.0.1:8000/ -H 'Host: mcp.example.com' \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-03-26' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

`mcp_domain.py` configures `MCPConfig(root_host="mcp.example.com", server_card_url=
"https://mcp.example.com")`. On that exact Host, `/` and `/server-card` reach the
same MCP server as `/mcp` and `/mcp/server-card`. The configured hostname joins
MCP's host allowlist; localhost remains available. Scheme, port and wildcards do
not belong in `root_host`. Configure DNS and the platform's custom domain separately.

A browser GET redirects to the public card path. Protocol POSTs and SSE requests
are routed directly, before JWT authentication and public admission. Tool catalog,
quotas and authentication are shared. Other REST routes retain their behavior.
Host matching is case-insensitive; a port is accepted, duplicate/malformed Host
headers are rejected, and forwarding headers never choose the dedicated host.

To change the regular endpoint, set `path="/api/mcp"`. `/mcp` is then disabled
unless explicitly retained with `path_aliases=["/mcp"]`. Aliases also serve their
`/server-card` paths and advertise the canonical endpoint. A configured
`server_card_url` takes precedence over derived URLs. Conflicting REST paths fail
at startup. ASGI submount prefixes are preserved.

Custom routing currently supports anonymous MCP and REST/JWT authentication.
OAuth deployments retain the native `/mcp` route; combining OAuth with custom
routing fails at startup until protected-resource discovery supports that mapping.
A different site's `/mcp` compatibility reverse proxy remains deployment configuration.
No application middleware or mutation of `app.user_middleware` is needed for routing.
### Relocating the documentation source

Relocation changes which source URL a namespace is bound to. It does not move
website files, verify that you own the target, or check that the target serves
the same documentation; those remain the operator's responsibility. Inspect with
`knowledge.inspect_page_source()` or `ainspect_page_source()`; relocate with
`knowledge.migrate_page_source(expected_source=old, target_source=new)` or
`amigrate_page_source(...)`, which is a dry run unless `dry_run=False`.

Runbook:

1. Verify that you own the target host and that it serves the same corpus at the
   same discovery path; only the host may differ.
2. Inspect the existing binding: filesystem, catalog, vector table, source URL and
   revision.
3. Run the guarded dry run. Its result reports the current binding twice, as
   `before` and `after`, with `changed=False`; it does not project a future state.
4. Apply with `dry_run=False`. Only the binding's source and revision change;
   pages, catalog rows and stored vectors stay as they are, so citations keep
   naming the old host until step 6.
5. Point every sync producer at the target (for this example `PAGE_DEMO_INDEX_URL`,
   which the `sync` mode and the `sync-docs` workflow read) and restart producers
   that captured their configuration at startup. A sync still configured with the
   old source is refused with "bound to another documentation source"; the
   binding is never rewritten by sync.
6. Run a normal sync against the target with `sync_pages` or `async_sync_pages`,
   using the same transform and `index_version`. Unchanged pages are republished
   with new citation URLs and their document embeddings are reused; changed
   content, a different `index_version` or invalid stored vectors re-embed as
   usual. An explicit `public_url` keeps deciding the citation host regardless of
   the discovery host.
7. If an apply fails after it started (timeout, lost connection, cancellation), do
   not assume a rollback: inspect the binding, or repeat the same guarded request,
   which is a no-op once the binding already names the target. Being at the target
   does not mean step 6 has happened.

Guards: HTTPS only; an unchanged discovery path, compared literally, so encoded or
otherwise equivalent spellings are rejected; the configured catalog and vector
tables; and a current source equal to `expected_source` or already equal to
`target_source`. The namespace lock shared with sync rejects a relocation during
an active sync or another relocation with `PageSourceBusy`; a sync started while a
relocation holds the lock waits for it. Readers keep working throughout. An
applied relocation bumps the namespace revision, so open `list_pages` cursors
report `restart_required` and must be re-obtained.

`migrate_page_source.py OLD_URL NEW_URL` calls `setup()` first, which on
uninitialized storage creates the page schema even in dry-run mode, then prints
the current binding, the dry-run result and what remains to be done; add
`--apply` only after reviewing them. It uses the database configured by
`public_pages.py`. No HTTP route or model/MCP tool is added automatically; keep
this an operator action.

### Typed page tools

`PageFileSystem.run_command_result` and `arun_command_result` return a
`PageCommandResult` with text, explicit errors, partial/truncated state, stop
reason and an optional line-based continuation command. Error status comes from
execution, never from matching words in documentation. Missing paths, invalid
grammar and unavailable storage are distinguished; incomplete grep is successful
but partial. Existing `run_command` and default chat tool text remain compatible.

The typed result's `max_output_bytes` bounds its full UTF-8 JSON value, including
metadata. Byte clipping clears line-based continuation so it cannot skip unseen
text. Narrow the command when no continuation is available. MCP protocol envelope
overhead is additional and remains subject to AgentOS's transport output limits.

Use `files.tools(transport="mcp", tool_name=..., description=...)` for native MCP
output schemas and `isError` failures. Successful structured results contain the
same command text plus status metadata. Applications can use the direct typed
result's `.text` or `.model_dump_json()` in custom chat presentation; product error
wording stays explicit. Default chat command tools keep their existing character
bound; typed direct/MCP results add the JSON byte bound.

`knowledge.get_tools(page_results=True, tool_name=..., tool_description=...)`
exposes native ranked SearchResult JSON through chat. Add `transport="mcp"` for
the same search result as MCP structured content/schema and execution errors,
and `async_mode=True` for async tools (`aget_tools` defaults to async). Both use
public page search and preserve alternatives, revisions, completeness and supplied
run reference tracking. Names, descriptions and score interpretation remain
application choices. Generic results expose `score`; an existing `confidence`
field remains a small application compatibility mapping. No feedback tool or
business rules move into the framework.

`page_tool_results.py` defaults to `check`, which validates configuration without
IO. It needs only `./cookbook/scripts/run_pgvector.sh` and `OPENAI_API_KEY`, and
uses the same `ai` database as the other cookbooks:

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_tool_results.py
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_tool_results.py sync
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/page_tool_results.py run "cat /installation.md"
```

`sync` publishes the example corpus once; `run` executes one command and prints
the typed result, then a missing path so the execution-derived error status is
visible. No tool is exposed automatically.


## Browser origins and previews

Start with a dedicated PostgreSQL database and `OPENAI_API_KEY`.

```sh
.venvs/demo/bin/python cookbook/05_agent_os/27_public_pages/browser_origins.py
```

Send these from a second terminal. The preview origin can start a paid run.
The other request should return HTTP 403 before a model call.

```sh
curl -i http://127.0.0.1:8000/agents/docs/runs \
  -H 'Origin: https://docs-qa.example.com' -F message=Hello -F stream=false
curl -i http://127.0.0.1:8000/agents/docs/runs \
  -H 'Origin: https://other.example.com' -F message=Hello -F stream=false
```

`browser_origins.py` passes `AgentOS(cors=CORSConfig(...))` with exact browser
origins plus `origin_regex`, matched against the whole Origin value. In
`CORSConfig`, `origins=[]` allows no exact origins and `None` selects settings
defaults. Existing base-app CORS origins and patterns are preserved unless
`merge_base_app=False` selects only the AgentOS settings. The existing
`cors_allowed_origins=[...]` argument keeps working as before; pass it or `cors`,
not both.

CORS wraps authentication, public admission and native MCP routing, so allowed
browsers receive consistent headers on 401/403/413/429 responses. With
`PublicSurface(enforce_browser_origins=True)`, the same origin policy also rejects
run/cancel requests and workflow WebSocket upgrades from unlisted or ambiguous
origins. Browsers send Origin on same-origin POSTs and WebSockets as well, so if
pages are served from the AgentOS's own domain, list that origin too. Missing
Origin remains valid for non-browser clients and does not bypass authentication
or quotas. Origin enforcement is opt-in for existing applications.

For public MCP with this option enabled, explicitly allowed browser origins and
patterns are accepted by the MCP transport's origin guard as well. Its existing
MCP host/origin settings remain in force. Normal MCP defaults are unchanged.
Deployment IP/proxy trust, selected origins and preview patterns remain application
configuration. No edits to `app.user_middleware` or identity callbacks are required.
