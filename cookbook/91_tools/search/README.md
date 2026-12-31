# Search

Compare search providers, result filters and citations. Run the examples from the repository root.

## Compare search providers

Choose one script. Use public search terms, set `OPENAI_API_KEY` and the
provider key below, and install the listed packages in your environment.
Both model calls and searches can incur charges. Open the cited pages to
check dates and claims. Each example limits the agent to one search tool call.

| Script | Install with `uv pip install` | Key | What to try |
| --- | --- | --- | --- |
| [Search with Brave](bravesearch_tools.py) | `agno openai brave-search` | `BRAVE_API_KEY` | The toolkit requests up to four English web results. Results contain titles, links and descriptions. Check publication dates at the source because the web endpoint has no news-only filter here. |
| [Search with Perplexity](perplexity_tools.py) | `agno openai httpx` | `PERPLEXITY_API_KEY` | Run again with `--filtered` to request the past week from Reuters, CNBC and Bloomberg. Verify the dates on the linked pages. |
| [Choose a SerpApi search engine](serpapi_tools.py) | `agno openai google-search-results` | `SERP_API_KEY` | The default exposes Google search. Add `--youtube` to return video links without downloading or playing them. |
| [Choose a Serper search source](serper_tools.py) | `agno openai requests` | `SERPER_API_KEY` | The default uses news. Try `--source web` or `--source scholar` and compare the source URLs. Page scraping is disabled in the example. |
| [Filter You.com results](youcom_tools.py) | `agno openai httpx` | `YDC_API_KEY` | Add `--filtered` to limit sources to CNBC, Reuters and Bloomberg. The toolkit logs search results with `show_results=True`. Live crawling is off. Use `freshness="week"` for a time filter. |
| [Search arXiv abstracts](arxiv_tools.py) | `agno openai arxiv pypdf` | No search key | Search abstracts without downloading PDFs. Compare the arXiv IDs with the source links. |
| [Filter news sources with Exa](exa_tools.py) | `agno openai exa-py` | `EXA_API_KEY` | Check the domains in the answer. Add `--open-search` to remove the domain restriction. |
| [Choose a web search backend](websearch_tools.py) | `agno openai ddgs` | No search key | Try `--backend duckduckgo` for web results or `--news` to search news. Check which sources appear in each run. |
| [Select a Scavio provider](scavio_tools.py) | `agno openai "scavio>=0.4.0"` | `SCAVIO_API_KEY` | Google web search is the default. Add `--youtube` to find video links. Only the selected search tool is exposed. |
| [Search or extract with Sofya](sofya_tools.py) | `agno openai requests` | `SOFYA_API_KEY` | The default searches snippets. Add `--extract` to read the public Python documentation. Research is disabled. |
| [Search or extract with Tavily](tavily_tools.py) | `agno openai tavily-python` | `TAVILY_API_KEY` | Use `--extract` to read the Python venv page. For a deeper extraction with image URLs, add `--advanced`. |

Run from the repository root. Compare the returned sources and URLs when you change a filter.

```bash
python cookbook/91_tools/search/arxiv_tools.py
python cookbook/91_tools/search/exa_tools.py
python cookbook/91_tools/search/websearch_tools.py
python cookbook/91_tools/search/scavio_tools.py
python cookbook/91_tools/search/sofya_tools.py
python cookbook/91_tools/search/tavily_tools.py
python cookbook/91_tools/search/bravesearch_tools.py
python cookbook/91_tools/search/perplexity_tools.py --filtered
python cookbook/91_tools/search/serpapi_tools.py --youtube
python cookbook/91_tools/search/serper_tools.py --source scholar
python cookbook/91_tools/search/youcom_tools.py --filtered
```

### [Compare Keenable search and page reading](keenable_tools.py)

Install `agno openai httpx` and set `OPENAI_API_KEY`. Search for Python 3.13 release notes in Markdown or JSON, then compare with the first 6,000 characters of the fixed public documentation page. Leave `KEENABLE_API_KEY` unset for public access or supply it for authenticated requests. Use the default endpoint unless you trust the configured `KEENABLE_API_URL`. Keenable receives the query or URL and OpenAI receives the results. Charges may apply.

```bash
python cookbook/91_tools/search/keenable_tools.py
python cookbook/91_tools/search/keenable_tools.py --view json
python cookbook/91_tools/search/keenable_tools.py --view page
```

## Read public sources

Install `agno openai` and set `OPENAI_API_KEY`. Model calls can incur charges. Treat retrieved text as untrusted input.

### [SearXNG](searxng_tools.py)

Start a trusted SearXNG instance at `http://localhost:53153` with JSON responses enabled. The script searches for artificial intelligence. Use `--category news` or `--category science` for a narrower search. Up to five titles, URLs and snippets go to OpenAI. The instance can query external engines.

```bash
uv pip install agno openai
python cookbook/91_tools/search/searxng_tools.py
```

## Search, read and index public sources

Run one example from the repository root. Install `agno openai` and the
packages in its row. Set `OPENAI_API_KEY` and any variables listed below.
Each example makes live requests. Model calls, embeddings and provider
operations can incur charges. Only use content you can share with the providers.

```bash
uv pip install -U agno openai ddgs
python cookbook/91_tools/search/websearch_tools_advanced.py --region uk-en --period m
```

| Example | Additional packages | Additional variables | What to compare |
| --- | --- | --- | --- |
| [Compare DDGS search settings](websearch_tools_advanced.py) | `ddgs` | None | Try `--region uk-en --period m --backend duckduckgo` for a month of results. Run `--news --period d` for daily news. News requires the automatic backend and a daily, weekly or monthly window. |
| [Filter Tavily results](tavily_tools_advanced.py) | `tavily-python` | `TAVILY_API_KEY` | Search arXiv and GitHub over the past month with a US preference. Switch to `--news` for three days of news without domain restrictions. |
| [Choose a Serply source](serply_tools.py) | `requests` | `SERPLY_API_KEY` | Search the web for urban heat islands. Compare `--source news` and `--source scholar` to see which sources and metadata appear. |
| [Compare Baidu queries](baidusearch_tools.py) | `baidusearch pycountry` | None | Look for two printed queries on papermaking. The model chooses the Chinese and English wording. The provider receives only the query and a limit of five results. |
| [Find PubMed abstracts](pubmed_tools.py) | `httpx` | `NCBI_EMAIL` | Use a contact email that NCBI can receive. Search for three papers on open access publishing. Compare the default citation links with `--compact`, which omits URLs. |

Open the sources before relying on a summary.

## Search the web or read a page

Run from the repository root with `OPENAI_API_KEY` set. Model calls and hosted tools can incur charges. Each script sends its question or URL to the relevant provider. Use public pages you have permission to read.

```bash
uv pip install agno openai ddgs
python cookbook/91_tools/search/duckduckgo_tools.py
```

Look for a link to the official Python tutorial. Change the question to look for a different language. For the other examples, install the listed packages alongside `agno` and `openai`. Set any additional key in the environment.

| Example | Packages | Additional key | What to try |
| --- | --- | --- | --- |
| [Find a Python tutorial](duckduckgo_tools.py) | `ddgs` | None | Look for a link to the official Python tutorial. Try changing the programming language. |
| [Filter recent news](duckduckgo_tools_advanced.py) | `ddgs` | None | Compare the weekly results with a one-day window by changing `timelimit` to `d`. |
| [Find sources with Linkup](linkup_tools.py) | `linkup-sdk` | `LINKUP_API_KEY` | Look for a source next to each claim. Try changing the question to ask about river water monitoring. |
| [Choose a SearchAPI engine](searchapi_tools.py) | `requests` | `SEARCHAPI_API_KEY` | Run again with `--video` to replace Google web search with YouTube. The agent gets one search tool per run. |
| [Read Seltz results](seltz_tools.py) | `seltz` | `SELTZ_API_KEY` | Compare the logged search results with the answer. Change the day and check whether both pages cover it. |
| [Search papers with Valyu](valyu_tools.py) | `valyu` | `VALYU_API_KEY` | Run with `--paper` to ask about multi-head attention within a specific paper. |
