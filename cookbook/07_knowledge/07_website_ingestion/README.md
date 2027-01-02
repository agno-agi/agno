# Build a Knowledge Agent from a website

Give Agno a URL and describe what your agent should know.

```python
report = knowledge.ingest(
    url="https://docs.agno.com",
    max_pages=25,
    instructions="Focus on building agents, tools and knowledge bases.",
    model="openai:gpt-6.1-terra",
)
```

On a live run, Agno discovered 4,163 documentation pages, chose 25 and indexed all 25. Your agent can search those pages immediately. Give it a new topic later and it will add pages without removing the ones you already loaded.

The examples store the page catalog in SQLite and searchable chunks in LanceDB under `tmp/`. Run all commands from this directory so each process opens the same files.

## Try the three-file example

Use Python 3.12 and an OpenAI API key. These examples make paid requests.

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -U "agno[os,openai,mcp,lancedb,website]"
export OPENAI_API_KEY=your_api_key

python knowledge.py
python knowledge_agent.py
uvicorn server:app --port 7777
```

When testing a source checkout before publication, replace the install command with `uv pip install -e ../../../libs/agnoctl -e "../../../libs/agno[os,openai,mcp,lancedb,website]"`.

1. [knowledge.py](knowledge.py) creates the collection. It discovers pages, selects up to 25 about agents, tools and knowledge, then chunks and embeds them.
2. [knowledge_agent.py](knowledge_agent.py) searches the saved pages and cites them. Try asking how to build your first agent.
3. [server.py](server.py) runs both agents. Only Super Agent receives the management toolkit. Keep this unauthenticated example on localhost. Configure authentication and restrict management access before deploying.

Open [the local API](http://localhost:7777/docs) or ask Super Agent to fill a gap from a second terminal.

```bash
curl -s http://localhost:7777/teams/superagent/runs \
  -F 'message=Load up to 5 pages from https://docs.agno.com about human approval. Tell me which pages failed.' \
  -F 'stream=false'
```

Ask “Which documentation pages are indexed?” Then try “Refresh the page about human approval.” Super Agent starts a background workflow and returns a run ID. You can continue chatting. Ask “How far along is it?” to see the latest progress on SQLite or PostgreSQL, or “Stop the refresh” to cancel. Pages already saved stay indexed. Ask for the final result to see any failed pages.

## Manage multiple knowledge bases

Run `uvicorn 08_multiple_knowledge_bases:app --port 7777` in place of the single-collection server. Ask “Which knowledge bases are available?” Then ask “Load three pages from https://www.agno.com into Website. Leave Product Docs alone.” Super Agent can manage both collections. The Knowledge Agent continues to search Product Docs alone.

Each conversation can have one knowledge job running at a time across all collections. Wait for it to finish or stop it before starting another in the same conversation.

Super Agent manages eligible local collections by default. A collection with only a catalog supports inspection. AgentOS adds the background workflow when a collection supports ingestion or refresh and the website reader is installed (`uv pip install "agno[website]"`). The tools operate on shared content. Deletion requires confirmation. File and text uploads are disabled. With authorization enabled, grant operators `knowledge:read`, `knowledge:write` and `workflows:manage-knowledge:run` as needed, plus `knowledge:delete` only for operators allowed to delete. The workflow uses AgentOS background execution. Configure a durable queue for deployments that need persisted jobs.

Keep the same collection names and catalog configuration on the server and workers. If a deployment changes a managed site's URL or namespace before a Super Agent refresh starts, the worker refuses the old request. List the collections again before retrying.

Turning off `manage_knowledge` and calling `resync(app)` withdraws the tools and blocks new submissions. A worker that picks up a queued job while management is disabled marks it failed. You can still check or stop a job that was already running.

If your application already uses the workflow ID `manage-knowledge`, AgentOS leaves it in place. Before reassigning that ID during an upgrade, let older queued runs finish. Older jobs record the ID alone. New jobs distinguish the built-in workflow from an application workflow with the same ID.

## Give Super Agent search only

If you used `OSManager(knowledge=...)` for read-only search, give Super Agent just the search tool. The shared collection needs a catalog and vector database. Set `manage_knowledge=False` to disable the built-in tools.

```python
from agno.os import OSManager
from agno.tools.knowledge import KnowledgeManagementTools
from knowledge import knowledge

search = KnowledgeManagementTools(knowledge=knowledge, include_tools=["search_knowledge_content"])
manager = OSManager(model="openai:gpt-5.6-luna", tools=[search], manage_knowledge=False)
```

To let Super Agent manage shared collections, register them on `AgentOS` as in [server.py](server.py). Management includes search, so omit the separate search tool.

## Try one example at a time

Each script imports the collection from `knowledge.py`. Importing it never starts an ingestion.

| Run | What to look for |
| --- | --- |
| `python 01_documentation.py` | Discover documentation and rank it locally with the default 25-page budget. |
| `python 02_product.py` | Add five pages from the product site. |
| `python 03_representative.py` | Ask a model to choose ten useful pages from a large index. |
| `python 04_by_topic.py` | Add team and workflow examples without removing existing pages. |
| `python 05_single_page.py` | Read one Markdown URL directly. |
| `python 06_refresh.py` | Run asynchronous ingestion twice and inspect unchanged pages. |
| `python 07_select_pages.py` | Choose up to three missing pages, inspect status and refresh the indexed website pages. |

## Selection and cost

`knowledge.ingest()` and `await knowledge.aingest()` return an `IngestionReport`. Inspect `sources`, `discovered`, `selection`, `selected`, `indexed`, `updated`, `skipped`, `failed`, `warnings` and `seconds`. Pass `on_progress=print` for interactive progress.

- The default budget is 25 pages. Set `max_pages` from 1 to 100. A budget of 1 skips discovery and reads one page. Existing `insert()` calls with a configured reader still work. In a notebook with in-memory SQLite, use `await knowledge.aingest(...)` to stay on the same connection.
- A section URL like `https://docs.agno.com/teams` selects from that section. If the index lists only child pages, Agno skips the unlisted landing page. Start at the site root for site-wide discovery. An explicit sitemap or Markdown index selects from its entries.
- Agno reads up to 16 indexes, follows nested indexes up to three levels and considers up to 10,000 candidates. If the indexes list only the starting page or no pages, Agno checks that page for navigation links within the requested section. Local ranking favors setup, concepts, examples and a mix of sections. Instructions without a model add keyword matches.
- With a model, Agno asks for a selection when the site exceeds the budget or you supply a goal. The model sees instructions and metadata for up to 160 candidates. A focused selection can return fewer pages than the budget. If the model finds no matches, you get a warning and no pages are embedded. Check `warnings` for invalid selections and ranking fallbacks.
- The default OpenAI client retries a transient error once. If you set `max_embedding_retries` on Knowledge, that policy handles retries instead. An exhausted rate limit or authentication failure stops further embedding. The report includes remaining pages without creating failed catalog entries for pages that never reached the embedder.
- The configured embedder receives selected new or changed chunks. The default uses OpenAI. A page can produce multiple chunks. Pages over 64,000 characters or 32 chunks fail individually.
- For an operator agent outside Super Agent, use `KnowledgeManagementTools(knowledge=knowledge)`. It selects pages locally by default. Pass `model` to enable model selection or use `discover_pages` and `ingest_pages` to select pages explicitly. Ingestion calls share `max_pages` (default 25) per collection per run. Check `remaining_pages` with `list_knowledge_bases`.

### Using an OpenAI-compatible gateway

For ingestion and search, configure `OpenAIEmbedder` with your gateway’s `base_url` and `api_key`, or supply its synchronous `openai_client`. If you supply both clients, `ingest()` uses the sync client and `aingest()` uses the async client.

With only an `async_client`, use `await knowledge.aingest(...)` on the same event loop as the client. LanceDB, PgVector, Chroma and Qdrant support this for ingestion. Search can still use a synchronous client, even through `asearch()`. Without a sync gateway configuration, queries may go to the default provider or return no results.

## Sources and refreshes

The default fetcher connects directly to public HTTP(S) sites on standard ports. It accepts uncompressed responses up to 2 MiB, rejects embedded credentials and query strings and keeps redirects on the same origin. A redirect to an unrelated page or a password form in the main HTML content fails the refresh and preserves the previous copy. When an index advertises a Markdown version of a rendered page, Agno prefers Markdown and cites the rendered page. Once an index links the two URLs, refreshing either one updates the same page. During discovery, a missing Markdown export (HTTP 404 or 410) falls back to the rendered page. With `max_pages=1`, the URL in the report reuses the saved source, so refreshing a Markdown page won’t switch it to HTML. An explicit `.md`, trailing slash or `/index.html` URL is fetched as written. A standalone Markdown URL keeps its own identity. Only the starting hostname is allowed by default. To follow links to a documentation subdomain, pass both hosts in `allowed_hosts=["www.example.com", "docs.example.com"]` or start at the docs URL.

Pass URLs from `discover()` to `ingest(urls=...)` on the same Knowledge instance with the same `user_id`. The instance remembers up to 1,000 recent Markdown and rendered URL pairs across owners. These hints are local to one worker and disappear on restart. Once a page is indexed, `refresh()` uses the source saved in the catalog.

External extraction is optional. Configuring `fetcher=ParallelPageFetcher()` on Knowledge with the import from `agno.knowledge.fetcher.parallel` can send selected URLs to Parallel through its API or keyless MCP service. A custom fetcher controls its own requests, redirects and fallback behavior.

If one page fails to download, retry its URL from `report.failed` with `max_pages=1`. Agno keeps the original download URL and citation.

If authentication or a rate limit stops the run, fix the credentials or wait for the limit to reset, then **repeat the original ingestion call**. Agno skips unchanged pages and rediscovers pages it never attempted.

Repeat the call to refresh the selected pages. A new selection may differ from the last one. To refresh a particular page, pass its URL from the report with `max_pages=1`. Each page has a stable identity scoped to the knowledge name and owner. Omit `user_id` for shared content. Use `scope="user"` on the toolkit for per-user writes. Keep the collection name and storage configuration stable.

SQLite with LanceDB and PostgreSQL with PgVector support replacing a page's vectors in one commit. A failed download or embedding leaves the prior version available. The catalog is saved separately. With these two storage combinations, rerun ingestion after an interrupted write.

Other stores can add and skip unchanged pages. Agno refuses to replace a changed page, including a change to its citation URL alone, unless the store supports safe replacement. LightRAG does not support this API.

You can also use the AgentOS `POST /knowledge/content/{content_id}/refresh` endpoint. It fetches the recorded page directly from its original host and preserves its owner. HTTP 202 acknowledges the request. During refresh the last published version stays available. Check the status endpoint’s `status_message` for the most recent error. AgentOS checks the collection's current `allowed_hosts`. Pages loaded through `Knowledge(fetcher=...)` follow the current collection settings, even if you change or remove the fetcher. For a per-call `page_fetcher` override, call `ingest()` again with the original fetcher. Automatic refresh leaves those pages intact. Refreshing a page preserves its edited name, description and metadata.

Ingestion never prunes other pages. For a complete synchronized Markdown site with managed PostgreSQL storage, see [DocsKnowledge](../06_docs_knowledge/README.md).

## Recover an interrupted first insert in Chroma

If Chroma saved the vectors before the catalog write failed, the page may still appear in search even though its catalog status is `failed`. A retry can report `cannot safely replace an existing page`.

1. Confirm you can still fetch the source. Removing the page deletes its searchable copy.
2. Find the failed row in `knowledge.get_content()` and verify its source URL and owner.
3. Call `knowledge.remove_content_by_id(row.id)` for that row only. If it returns `True`, run `knowledge.ingest(url=url, max_pages=1)` with the original URL and fetcher.

For a user-owned page, pass the same `user_id` to all three calls. Keep the rest of the collection intact.
