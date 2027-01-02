# DocsKnowledge

Use `DocsKnowledge` to search sections of a documentation site, read the pages they came from and browse the site as Markdown files.

```python
from os import environ

from agno.db.postgres import PostgresDb, create_postgres_engine
from agno.knowledge import DocsKnowledge

engine = create_postgres_engine(environ["DB_URL"])
db = PostgresDb(id="docs-agent-db", db_engine=engine)
docs = DocsKnowledge(db=db, url="https://docs.agno.com")
report = docs.refresh()
print(report)
```

## Run the examples

Install the local checkout with `pip install -e 'libs/agno[pages,openai,os]'`. Use PostgreSQL with pgvector and a synchronous psycopg or psycopg2 driver. For a local database you can use `./cookbook/scripts/run_pgvector.sh`. The setup role needs permission to create the tables and indexes. Have an administrator install the vector extension first if necessary.

```bash
export DB_URL=postgresql+psycopg://ai:ai@localhost:5532/ai
export DOCS_URL=https://docs.agno.com
python cookbook/07_knowledge/06_docs_knowledge/04_refresh.py --dry-run
```

The dry run calls `docs.apreview_refresh()` (or `docs.preview_refresh()` for
synchronous code). It compares the published paths with the site's index links.
Existing paths still need inspection. The count guard predicts AgentOS behavior.
Direct SDK refreshes use the validation callback you supply.

To publish, run `01_index.py` with `OPENAI_API_KEY` set. **The first refresh embeds the entire site.** Start with a small site you control to limit cost. Searches also call the embedder. The two custom vector examples each build a separate index.

| Example | What to try |
| --- | --- |
| [01_index.py](01_index.py) | Create the index from the site's `llms.txt`. |
| [02_agent.py](02_agent.py) | Let an agent decide when to search. |
| [03_agent_os.py](03_agent_os.py) | Expose the indexed site through AgentOS. |
| [04_refresh.py](04_refresh.py) | Check for changes asynchronously and report progress. |
| [05_embedding.py](05_embedding.py) | Pick an embedding model and dimensions. |
| [06_pgvector.py](06_pgvector.py) | Supply a PgVector table and HNSW configuration. |
| [07_full_page.py](07_full_page.py) | Read the exact revision that produced a hit. |
| [08_filesystem.py](08_filesystem.py) | Browse files and give an agent read-only tools. |
| [09_local.py](09_local.py) | Index a development server and cite its browser URL. |
| [10_page_context.py](10_page_context.py) | Start each turn with excerpts and use tools for more detail. |
| [11_shared_tools.py](11_shared_tools.py) | Register the same search and filesystem tools with an Agent and MCP. |

## PostgreSQL connections

Use a direct PostgreSQL endpoint or a session pool for `DocsKnowledge` and
`Knowledge(page_store=...)`. A refresh keeps one advisory lock for the
namespace across several transactions. [Transaction pooling](https://www.pgbouncer.org/features.html)
can move the next transaction to a different PostgreSQL session and leave
the lock behind. This applies to sync, async and streaming refreshes.

If the rest of your app uses transaction pooling, give the collection its
own synchronous `PostgresDb` pointing to the same database and schema.
Use that database for the collection's custom storage adapters too.

```python
app_engine = create_postgres_engine(app_url, pooler_mode="transaction")
app_db = PostgresDb(id="app-db", db_engine=app_engine)

docs_engine = create_postgres_engine(session_url, pooler_mode="session")
docs_db = PostgresDb(id="docs-agent-db", db_engine=docs_engine)
docs = DocsKnowledge(db=docs_db, url="https://docs.agno.com")
report = await docs.arefresh()
```

For a direct endpoint, omit `pooler_mode` or pass `"direct"`. For a session
pool, pass `"session"` so Agno sets the page pool's query and lock timeouts
after connecting. Configure the pooler to retain the backend until disconnect
and reset session state on release. Allow enough backend connections for
the bounded page pool (up to eight per collection per process) and your
other traffic.

Confirm the endpoint with your provider. `pooler_mode` declares how the
endpoint is configured. It cannot change the pooler. Neither the port nor
seeing the same backend twice proves session affinity. Agno accepts ordinary
engines on any port, but constructing page storage with a declared
`"transaction"` or `"statement"` endpoint fails before setup can write.
Undeclared endpoints remain the operator's responsibility.

The page pool reuses the source engine's connection arguments, including
[trusted CA configuration](../../06_storage/postgres/README.md#verify-a-managed-postgresql-connection).
Keep the same collection ID, tables and namespace on every replica so refresh,
setup and source migration coordinate on the same lock.

## Configure the site

`DocsKnowledge(db=..., url=...)` accepts a site root or an explicit `llms.txt` URL. A concatenated `llms-full.txt` file cannot serve as a page index. For example, `https://example.org/guide/` and `https://example.org/guide/llms.txt` identify the same collection. Links must stay on that origin under the index directory. A link to `agent.md` appears as `/agent.md` in the filesystem and `https://example.org/guide/agent` in search and page reads. Set `public_url` to replace the citation base, including its path. This never authorizes a second fetch origin.

To index a local site, pass its URL directly.

```python
docs = DocsKnowledge(db=db, url="http://localhost:3000")
```

HTTP is accepted only for `localhost`, `127.0.0.1`, `[::1]` and `host.docker.internal`. Local requests stay on the configured origin, reject redirects and retain the page fetch limits. Other sites require public HTTPS on port 443. Treat the source URL as trusted configuration. If users can supply it, restrict it to the sites your application permits.

The Docker example assumes the site listens on port 3000 and serves links relative to the index or on the Docker host origin. To run outside Docker, set `LOCAL_DOCS_URL=http://localhost:3000`. Use a separate collection for development.

- `id` determines the generated storage names. It defaults to a digest of the normalized index URL. Give a collection an explicit ID if the source may move. Use unique IDs and distinct Registry names for separate collections.
- `name` and `description` describe the collection. The name defaults to the ID. Renaming leaves storage intact. Agent and Team configurations refer to knowledge by name, so update saved references on rename. AgentOS also generates its own management ID from the name, database ID and table.
- `db` supplies the content catalog, schema and engine. The defaults use a shared `agno_docs_files` table with a distinct namespace per ID and a separate hashed PgVector table per ID. The coordinator uses its bounded pool with the database's connection configuration. All adapters must point to the same PostgreSQL database.
- `page_store` overrides the PostgreSQL-backed FileSystem. Supply a resolved shared namespace. Both `DocsKnowledge` and `Knowledge(page_store=...)` now reject user-scoped and user-bound stores because the page coordinator writes to the shared partition. Defaults are 4 MiB per file and 256 MiB per namespace. The coordinator also caps a sync at 20,000 pages and 256 MiB. Reserve each explicit namespace for one collection within the catalog. Use `docs.filesystem` for read-only access. Writing directly to the backing store bypasses coordinated publication.
- `embedder` overrides PgVector's OpenAI default (`text-embedding-3-small`, 1,536 dimensions). Other embedders must accept a `timeout` keyword. HNSW supports 1 to 2,000 dimensions here. With `vector_db=PgVector(...)`, configure the embedder on PgVector alone. A dimension change needs a compatible new table and collection.
- `max_results` defaults to 10. `query_transformer` and `reranker` apply to `search` and `asearch`. For direct ranked results, use `search_pages` or `asearch_pages` with up to three alternative phrasings and a limit of 1 to 20. The page coordinator always uses hybrid search.

## Refresh and serve

Construction validates configuration without opening a connection. Run `refresh()` or `await arefresh()` from a job or deployment hook to publish the site. `refresh()` is the inherited `Knowledge.sync_pages()` with this collection's `url`, `public_url`, `transform` and `index_version` filled in, so use it instead of calling `sync_pages()` directly.

In [03_agent_os.py](03_agent_os.py), `AgentOS(knowledge=[docs], ...)` prepares storage at startup without fetching or indexing the site. AgentOS also discovers `docs` on an agent. Sharing the collection runs setup only once. Set `auto_provision_dbs=False` to skip both database provisioning and Knowledge setup at startup.

If a pending migration can repair an older catalog, AgentOS logs a warning and starts. Run `POST /databases/all/migrate` even when only the Docs agent uses the database. The next read retries setup. Other setup errors, including an unreachable database, a source mismatch or an incompatible schema, stop startup.

Standalone `DocsKnowledge` prepares storage on the first read or refresh. Call `setup()` or `await asetup()` to validate it earlier. Concurrent callers on the same instance share setup. Setup runs separately from refresh jobs. Up to two collections can initialize at once per process. Time spent waiting for a setup worker counts toward the 60-second setup timeout. The read timeout starts after setup finishes. If setup fails, the next request can retry.

After running `01_index.py`, start the AgentOS example with Python or run `uvicorn 03_agent_os:app` from this directory.

```python
def check_index(discovered: int, published: int) -> None:
    if published and discovered < published // 2:
        raise ValueError("Unexpected drop in page count")


report = await docs.arefresh(validate_discovery=check_index, on_progress=print)
if report.status == "partial":
    print(report.errors, report.failed_paths)
```

Both callbacks are synchronous. Discovery validation runs under the namespace lock before page downloads and may abort by raising. The threshold above is an example application policy. A progress callback receives `PageSyncProgress` in the calling thread for `refresh()` or on the worker for `arefresh()`. Use `stream_refresh()` or `astream_refresh()` for snapshots followed by a `SyncReport`. Close streams early with `close()` or `await aclose()` if you stop consuming them.

Refresh fetches pages again and checks normalized content and existing vectors. Each page publishes its catalog row, body and sections in a single transaction. A partial run can include successful updates. Retry after resolving errors.

Incomplete discovery and failed pages prevent pruning. When discovery is incomplete, refresh logs a warning with the total issue count and up to 20 reasons, such as `https://example.org/llms.txt line 42: unsupported entry`. Malformed entries are identified by line number only, and URL credentials and query strings in rejected links are redacted. Use entries like `- [Tools](tools.md)` in your index. A bare URL, an autolink such as `<https://example.org/tools.md>` or a placeholder such as `[Tools](#)` can trigger `incomplete_discovery`. Links within descriptive prose are ignored. A complete, successful refresh also removes obsolete failed attempts for pages that were never published.

Each read checks the source binding in the same database snapshot as the results. After moving a source, update the URL on all serving replicas. Replicas still configured with the previous URL will reject reads. Inspect `inspect_page_source()` and use the dry run of `migrate_page_source()` before an intentional HTTPS relocation with the same index path.

Pass `knowledge=docs, search_knowledge=True` to an Agent or Team. For custom prefetch, register `AgentOS(db=db, agents=[agent], knowledge=[docs])` and leave knowledge off that agent. Use `Registry(knowledge=[docs])` for saved configurations. The management API can list catalog rows and search. Page updates and deletes go through refresh. AgentOS rejects generic uploads, per-row refreshes, edits and deletes on managed pages with HTTP 400. Page search does not support metadata filters.

Use `read_page` for bounded slices, `list_pages` for pagination and `grep_pages` for exact matches. Each has an async variant prefixed with `a`. Pass a hit's `revision` to `read_full_page`. A changed revision raises `PageChanged` and an oversized page returns `None`. Check `partial`, `truncated`, `omitted_count` and `warnings` when interpreting search results. An incomplete result cannot establish absence.

```python
search_tools = docs.get_tools(page_results=True, transport="mcp")
file_tools = docs.filesystem.tools(transport="mcp")
result = docs.filesystem.run_command_result('rg -il "Agent" /')
print(result.text, result.errors)
```

The default tool transport is chat. The adapter caches bounded bodies per instance and checks current publication before reuse. PostgreSQL remains authoritative across replicas.

## Share tools with Agent, Team and MCP

[11_shared_tools.py](11_shared_tools.py) uses its own named storage. Install the MCP extra
with `pip install -e 'libs/agno[pages,openai,os,mcp]'`. Set `DB_URL`, `DOCS_URL` and
`OPENAI_API_KEY` as above. To publish a small site and serve it, run these commands
from this directory. The first command embeds the site. Starting the server alone
leaves the index untouched.

```bash
python 11_shared_tools.py --refresh
python 11_shared_tools.py --check "How do I create an agent?" /first-agent
python 11_shared_tools.py
```

Choose a question and an indexed site path for `--check`. It prints a direct search
and page read, then runs one separate evaluation search for the same question.
`SearchEval(search=search, cases=cases, match_on="path", corpus=docs)` checks the
published revision and scores only the sections the tool kept within its byte
budget. An empty result is a miss. An explicit tool failure counts as an error.
Use `tool_name="search_manual"` for a multi-tool toolkit. Registered searches
receive `query=`. For other signatures, pass a positional search callable.

Pass the same list to `Agent(tools=...)`, `Team(tools=...)` and
`MCPConfig(tools=..., default_tools=False)`. Each shared toolkit provides both sync and
async execution. The default `chat` transport still returns strings and `mcp` still
publishes typed results, including command metadata.

- `docs.search_tool()` returns JSON text to the model. MCP also gets the structured
  payload and matching score schema. Each query and
  up to three alternatives must be nonblank and at most 500 characters each.
  No matches and partial coverage are successful. Invalid input and outages fail
  explicitly.
- `docs.filesystem.tool()` returns readable text and reports command
  failures, missing paths, empty indexes and unavailable storage as errors.
  Use `empty_index_message` and `unavailable_message` to customize the defaults
  `The page index is empty.` and `page_unavailable`. The command JSON budget defaults
  to 32,000 bytes. Direct callers can inspect `run_command_result(...).empty_index`
  without parsing text. This flag stays out of the existing MCP response.
- Set `name`, `title` and `description` on either factory. They return one toolkit
  each. The original `get_tools(page_results=True, transport="shared")` and
  `filesystem.tools(transport="shared")` keep their arguments and return types.
  Use `get_tools()` for document search.

## Format search results and context

Set `search_result_format` once on `DocsKnowledge`. The search tool and automatic
context use the same citation URLs, scores and JSON byte limit.

```python
from agno.knowledge import DocsKnowledge, SearchResultFormat

docs = DocsKnowledge(
    db=db,
    url="https://docs.agno.com",
    search_result_format=SearchResultFormat(
        score_field="confidence",
        score_precision=3,
        strip_trailing_slash=True,
    ),
)
context = docs.context()
search = docs.search_tool(name="search_docs")
```

For a shorter tool response, override the format on that tool. This replaces the
entire format, so the score field here returns to `score`. The context and other
tools keep the instance settings.

```python
quick_search = docs.search_tool(
    name="quick_search",
    search_result_format=SearchResultFormat(max_output_bytes=12_000),
)
```

`context()` accepts the same override. Without a configured format, `search_tool()`
and `context()` use `SearchResultFormat()`. The chat and MCP versions of
`get_tools(page_results=True)` return rich results unless you set a format.
`get_tools()` still returns a document search tool.

`docs.search_pages()` and `docs.asearch_pages()` always return a rich `SearchResult`
with storage paths, chunk IDs and ranks. To format an existing result and read the
matching pages without another search, use the context provider's format.

```python
result = docs.search_pages("How do I add memory?", alternatives=["agent memory"])
sections = context.search_result_format.format(result)
reader = docs.context(expand_pages=True)
print(reader.expand(sections).render())
```

Use `await reader.aexpand(sections)` for asynchronous reads. These direct calls
return evidence for inspection. The token limit applies when Agno builds the automatic message.
`to_site_path("/foo.md.md")` returns `"/foo.md"` and `to_page_path("/foo.md")` reverses it.
Both helpers live in `agno.knowledge.page`. Cite the returned URL, which includes the public site's prefix.

The compact search normalizes whitespace, limits each phrase to 500 characters and keeps the
first three distinct alternatives. Direct rich searches retain strict validation. The compact
search requests the full 32,000-byte rich allowance, then drops whole sections from the tail
until the JSON fits `max_output_bytes` (24,000 by default). The default matches
`json.dumps` escaping. Set `ensure_ascii=False` for UTF-8 text. Check `partial`, `warnings`,
`truncated` and `omitted_count` even when all sections were omitted. The `invalid_hit` warning means a
section had a non-finite score or a path that could not safely identify a page. These
sections count toward `omitted_count` and leave other results in rank order.
For clients that call the retrieval score `confidence`, set `score_field="confidence"`. This score measures relevance.

## Automatic context

Pass `context=docs.context()` to an Agent or Team. Each turn searches the current
question once. When space is tight, the first section from each distinct page
gets priority over additional sections from the same page. The [example](10_page_context.py)
adds search and read tools for details the excerpts leave out.

The default `max_tokens=4000` includes the wrapper, citations and warnings. It
excludes the question, history and later tool replies. Agno budgets four
characters per estimated token, so the default allows 16,000 characters.
Actual token counts vary by model, language and formatting.

To search with the previous question and both questions combined as alternatives,
use `docs.context(include_previous_query=True)`. Agno uses the original user
input so dependencies added to the model message stay out of the query.

Full-page reads are opt-in. Use `docs.context(expand_pages=True)` to read pages
at their search revisions. Changed, missing and oversized pages keep their excerpts.
Setting `max_page_chars` (24,000 by default for reads) or `expansion_timeout`
also enables reads unless you set `expand_pages=False`. Each read has a two-second
limit within the shared timeout. Use `docs.context(expand_pages=True, max_tokens=None)`
to restore the previous behavior.

Pass `renderer=` a function that receives `PageEvidence` and returns text. It can inspect
`error`, the original compact `search`, and each page's `coverage`, `unavailable` flag and
`body`. Call `evidence.render()` for the default format. A custom renderer runs
once. Agno omits its output if it exceeds the limit. Use `max_tokens=None` if
the renderer handles its own budget. Direct search raises
`SearchUnavailable` on an outage. Set `unavailable_message` on `SearchResultFormat` to customize
the safe message used by context, chat and MCP.

## Normalization and reindexing

`format="markdown"` preserves Markdown with the coordinator's line-ending normalization. `"fumadocs"` and `"mintlify"` convert MDX components, remove the index preamble and strip top-level imports and exports. Fumadocs also decodes serializer escapes by default. For more control, pass `transform=DocumentationMarkdown(...)` instead of `format`.

New collections automatically include the built-in profile, Agno's behavior revision for that profile and effective options in the existing index fingerprint. Changes to those inputs, model, provider, dimensions or chunking invalidate matching embeddings. Changing citation URLs, display names or search tuning alone does not require new embeddings. Use `refresh(reindex=True)` to force a rebuild.

For a custom callable accepting `(text, *, path)` or custom component renderers, supply `index_version` and change it when behavior changes. An explicit version replaces automatic normalization versioning. Lower-level `Knowledge.sync_pages` and its async and streaming variants retain their existing version semantics.

## Adopt an existing index

Use the original content database and catalog, filesystem table and namespace, vector table, embedder, source, transform and version. Generated names are for new collections. This example adopts a Fumadocs site. Set `DB_URL` and `DOCS_URL` to the existing database and source. Set `DOCS_PUBLIC_URL` if the site uses a different citation URL. Replace the example names and search settings with the values from your existing configuration. If you customized the catalog, pass its original `knowledge_table` to `PostgresDb`.

```python
from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.page import DocumentationMarkdown, PageSearchConfig

db = PostgresDb(db_url=environ["DB_URL"], db_schema="ai")
docs = DocsKnowledge(
    id="agno-docs",
    name="Docs Knowledge",
    db=db,
    url=environ["DOCS_URL"],
    public_url=environ.get("DOCS_PUBLIC_URL"),
    transform=DocumentationMarkdown(profile="fumadocs", strip_esm=False),
    index_version="1",
    namespace="agno-docs",
    files_table="docs_files",
    vectors_table="docs_knowledge",
    embedder=OpenAIEmbedder(id="text-embedding-3-small", dimensions=1536),
    page_search=PageSearchConfig(
        enable_seqscan=False,
        parallel_setup_cost=0,
        parallel_tuple_cost=0,
        max_parallel_workers_per_gather=4,
        min_parallel_table_scan_size=0,
    ),
)
docs.setup()
print(docs.inspect_page_source())
```

Set any of `namespace`, `files_table` and `vectors_table` independently. Omitted values
keep the existing defaults of `docs-<ID hash>`, `agno_docs_files` and `docs_<ID hash>`.
Table names are unqualified PostgreSQL identifiers in `db.db_schema`. Allow room for
the `_knowledge` suffix on the files table. The shared namespace follows FileSystem
normalization. Use an explicit `page_store` for different limits or a separate schema,
and `vector_db` for custom index settings or a separate vector schema. Configure
names on each supplied adapter. Combining `page_store` with `namespace` or `files_table`,
or `vector_db` with `vectors_table`, raises an error.

Switching from equivalent adapters preserves the namespace lock, source binding,
page revisions and vectors without a migration or re-embedding.
Keep the original name for saved references. Compare the printed binding and a few page revisions with the old instance before refreshing. An unchanged site with valid vectors should report `unchanged`. **Removing the explicit version switches fingerprints and rebuilds the index on the next refresh.** Schedule this deliberately if you want to switch to automatic versioning.

If setup raises `SchemaOutdatedError`, stop writers and back up the database. Verify the exact schema and table. For a legacy filesystem keyed by `(namespace, path)`, review [the PostgreSQL migration](../../../libs/agno/migrations/migrate_filesystem_postgres.py) and run `DbFileSystem(db=db, table_name="docs_files", db_schema="ai").upgrade_schema()` once on the matching database. This adds the shared user partition. Run setup again before serving traffic. Setup never performs this migration. If setup reports missing data columns, verify the table name and restore the correct schema from backup before starting.

## Search tuning

The default DocsKnowledge HNSW search breadth is 200, matching the vector candidate limit. Generic HNSW defaults to 5. Wider searches can improve approximate recall at the cost of more work. `PageSearchConfig` already requests custom plans for the namespace index. The sequential scan and parallel cost overrides in the adoption example depend on your corpus and PostgreSQL resources. Benchmark recall at 5 and 10, conceptual queries and latency under concurrent load before copying those settings. Parallel alternative queries disable PostgreSQL worker fan-out.

The coordinator batches OpenAI sections within a page and query alternatives within a search. It caps batches at 100, supplies supported dimensions, sets zero SDK retries and limits each call to the smaller of 30 seconds and the remaining operation budget. Enabling batch mode on the embedder is unnecessary for these calls.
