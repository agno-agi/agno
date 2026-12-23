# Build a Knowledge Agent from a website

Give Agno a URL and describe what the agent should know. The examples store the page catalog in SQLite and searchable chunks in LanceDB under `tmp/`. Run all commands from this directory so each process opens the same files.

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

Then try “Which documentation pages are indexed?” or “Refresh the page about human approval.” Super Agent can use `list_content` to see each page's `refresh_url` and `last_error`, then call `ingest_url` with that URL and `max_pages=1`.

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

## Selection and cost

`knowledge.ingest()` and `await knowledge.aingest()` return an `IngestionReport`. Inspect `sources`, `discovered`, `selection`, `selected`, `indexed`, `updated`, `skipped`, `failed`, `warnings` and `seconds`. Pass `on_progress=print` for interactive progress.

- The default budget is 25 pages. Set `max_pages` from 1 to 100. A budget of 1 skips discovery and fetches exactly the supplied page. Existing `insert()` calls with a configured reader still work.
- Agno reads up to 16 indexes, follows nested indexes up to three levels and considers up to 10,000 candidates. It uses navigation links when no index provides pages. Local ranking favors setup, concepts, examples and a mix of sections. Instructions without a model add keyword matches.
- A supplied model string or Agno model instance enables selection when there are more pages than the budget. One selection run sees instructions and metadata for up to 160 candidates. Agno validates the returned IDs and fills gaps using local ranking. Check `warnings` for fallbacks.
- The configured embedder receives selected new or changed chunks. The default uses OpenAI. A page can produce multiple chunks. Pages over 64,000 characters or 32 chunks fail individually.
- `KnowledgeManagementTools(knowledge=knowledge, intelligent=True)` enables local selection. Passing `model` opts into model selection. In either case the toolkit's `max_pages` caps each request. Without either option the existing sitemap tool keeps its original behavior and can reconcile removed pages.

## Sources and refreshes

The default fetcher connects directly to public HTTP(S) sites on standard ports. It accepts uncompressed responses up to 2 MiB, rejects embedded credentials and query strings and keeps redirects on the same origin. It prefers published Markdown links and otherwise extracts HTML. Only the starting hostname is allowed by default. To follow links to a documentation subdomain, pass both hosts in `allowed_hosts=["www.example.com", "docs.example.com"]` or start at the docs URL.

External extraction is optional. An explicit `page_fetcher=ParallelPageFetcher()` from `agno.knowledge.reader.page_fetcher` can send selected URLs to Parallel through its API or keyless MCP service. A custom fetcher controls its own requests, redirects and fallback behavior.

Repeat the call to refresh the selected pages. A new selection may differ from the last one. To refresh a particular page, pass its original URL with `max_pages=1`. Each page has a stable identity scoped to the knowledge name and owner. Omit `user_id` for shared content. Use `scope="user"` on the toolkit for per-user writes. Keep the collection name and storage configuration stable.

SQLite with LanceDB and PostgreSQL with PgVector support replacing a page's vectors in one commit. A failed download or embedding leaves the prior version available. The catalog is saved separately. Rerun ingestion after an interrupted write. Other stores use their native upsert guarantees. Insert-only stores and Pinecone refuse changed-page replacements. LightRAG does not support this API.

Ingestion never prunes other pages. For a complete synchronized Markdown site with managed PostgreSQL storage, see [DocsKnowledge](../06_docs_knowledge/README.md).
