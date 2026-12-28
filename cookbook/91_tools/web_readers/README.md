# Web readers

Follow a redirect, extract an article or read a website. Run the examples from the repository root.

## Read public sources

Install `agno openai` and set `OPENAI_API_KEY`. Model calls can incur charges. Treat retrieved text as untrusted input.

### [Jina Reader](jinareader_tools.py)

Ask for three things you can build with Agno. The agent reads a fixed GitHub URL through Jina Reader and streams its answer. The tool limits the source to 4,000 characters and marks longer results as truncated. Set `JINA_API_KEY` if your Jina account requires authentication. Try asking which projects on the page use teams.

```bash
uv pip install agno openai
python cookbook/91_tools/web_readers/jinareader_tools.py
```

### [Newspaper](newspaper_tools.py)

Use Newspaper to parse Wikipedia’s article on language models. The script asks OpenAI to explain the first 4,000 characters and stops if the article cannot be read. Try asking for a definition in a single sentence. Install Newspaper3k and Newspaper4k in separate environments because both provide the `newspaper` module.

```bash
uv pip install agno openai newspaper3k lxml_html_clean
python cookbook/91_tools/web_readers/newspaper_tools.py
```

### [Newspaper4k](newspaper4k_tools.py)

The script fetches a fixed Rocky Mountaineer article and shares up to 4,000 characters with OpenAI. The model cannot choose another URL. Use only content you have permission to share. The page must be accessible to Newspaper4k.

```bash
uv pip install agno openai newspaper4k lxml_html_clean
python cookbook/91_tools/web_readers/newspaper4k_tools.py
```

## Preview a tool before using a service

Run the script from the repository root in an activated environment. Without
a flag it prints help. The flagged commands use `OPENAI_API_KEY` and can incur
charges. See also the [temporary Morph edit](../models/README.md#review-a-morph-edit).

### Run an Apify Actor

Install `agno openai requests apify-client` and set `APIFY_API_TOKEN`. Review
the selected Actor, its current inputs, permissions and pricing before running.
Only process public data you have permission to share with Apify and OpenAI.
Registration reads the current Actor schema. Jobs can incur separate charges.

```bash
python cookbook/91_tools/web_readers/apify_tools.py --run web
```

[Choose an Actor](apify_tools.py) with `--run web` for research, `page` for
a single page, `places` for Prague coffee shops or `trends` for public hashtag
themes. `trip` combines a web search and a place lookup. Check the row counts
and sources. Asking for a small result set does not enforce a spending limit.

[Limit a job search](apify_tools_job_search.py) with a hook that clamps
`maxJobs` to 1–10 and trims each returned job to five fields. This assumes the
selected Actor still supports that parameter and those fields.

```bash
python cookbook/91_tools/web_readers/apify_tools_job_search.py --run
```

## Search, read and index public sources

Run one example from the repository root. Install `agno openai` and the
packages in its row. Set `OPENAI_API_KEY` and any variables listed below.
Each example makes live requests. Model calls, embeddings and provider
operations can incur charges. Only use content you can share with the providers.

| Example | Additional packages | Additional variables | What to compare |
| --- | --- | --- | --- |
| [Choose an Oxylabs lookup](oxylabs_tools.py) | `oxylabs` | `OXYLABS_USERNAME`, `OXYLABS_PASSWORD` | Start with Google reviews. Use `--lookup product` for one ASIN, `--lookup compare` for US and UK listings or `--lookup page` to read the Agno overview as Markdown. |
| [Search and read with Spider](spider_tools.py) | `spider-client` | `SPIDER_API_KEY` | Find Python documentation. Add `--read` to request a Markdown scrape of the first result. Crawling stays off. |
| [Choose an Anakin operation](anakin_tools.py) | `httpx` | `ANAKIN_API_KEY` | Use `--mode search` for results, `--mode scrape` to read a guide or `--mode map` to list site links. The latter two submit jobs and poll for completion. |
| [Read or index Wikipedia](wikipedia_tools.py) | `wikipedia qdrant-client` | None | Get the summary of the article on machine learning. Use `--index` to embed the summary with OpenAI, search it in memory with Qdrant and print the chunk count. |

The indexed examples use a fresh in-memory collection. Nothing needs to be
started or deleted in a separate database. Inspect the source URLs before
relying on a summary.

## Look up information without changing an account

Start with the [redirect example](web_tools.py). It sends a HEAD request to the Python website and prints the final URL.

```bash
uv pip install agno httpx
python cookbook/91_tools/web_readers/web_tools.py
```

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [Follow a public redirect](web_tools.py) | Direct | `httpx` | None | Use a trusted public URL. If the destination matches the input, there may be no redirect or the request may have failed. |

## Read a public page

Run from the repository root with `OPENAI_API_KEY` set. Model calls and hosted tools can incur charges. Each script sends its question or URL to the relevant provider. Use public pages you have permission to read.

Install `agno openai` and the packages listed for your example.

| Example | Packages | Additional key | What to try |
| --- | --- | --- | --- |
| [Read a page with AgentQL](agentql_tools.py) | `agentql playwright` | `AGENTQL_API_KEY` | Install Chromium with `python -m playwright install chromium`. This opens a visible browser. Look for the Example Domain heading. |
| [Read Markdown with Bright Data](brightdata_tools.py) | `requests` | `BRIGHT_DATA_API_KEY` | Use an active Web Unlocker zone. Set `BRIGHT_DATA_WEB_UNLOCKER_ZONE` if its name differs from `web_unlocker1`. Check the link in the answer against the page. |
| [Trim a page with Crawl4AI](crawl4ai_tools.py) | `crawl4ai playwright` | None | Install Chromium with `python -m playwright install chromium`. Use `--short` to send the first 1,000 characters instead of 5,000. |
| [Read one page with Firecrawl](firecrawl_tools.py) | `firecrawl-py` | `FIRECRAWL_API_KEY` | The default reads one page. `--crawl` submits a crawl with a requested limit of two pages and can consume extra credits. |
| [Choose an extraction format](scrapegraph_tools.py) | `scrapegraph-py` | `SGAI_API_KEY` | Compare the default structured fields with `--format markdown` or `--format html`. Check that each format yields the same heading. |
| [Extract article text with Trafilatura](trafilatura_tools.py) | `trafilatura` | None | Use `--metadata` for JSON with metadata. Compare the details available in each result. |
