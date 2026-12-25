# Agent guides

Run these scripts from the Agno repository root in an activated virtual environment. Each sends sample data to a model and can incur charges. Use sample prompts and keep API keys private.

## Build, run and debug

Set `ANTHROPIC_API_KEY`. These scripts give Claude access to the public Hacker News top stories API. Compare the source links with the headlines.

```bash
uv pip install -e libs/agno anthropic sqlalchemy
python cookbook/99_docs/agents/hacker_news.py
python cookbook/99_docs/agents/news_events.py
python cookbook/99_docs/agents/news_events.py --events
python cookbook/99_docs/agents/news_cli.py
```

- [Stream a digest](hacker_news.py). Add `--debug` to inspect the tool calls. Debug logs can contain prompts and results, so keep them private.
- [Inspect the run](news_events.py). The default prints the final text and run ID. With `--events`, look for the tool name before the streamed answer.
- [Chat in the terminal](news_cli.py). Ask for three headlines, then ask which sounds most relevant to developers. Type `exit` to close the session and remove its temporary SQLite history.

## Switch tools and validate output

Set `OPENAI_API_KEY`. The first two examples also access market or search services. Quotes can be delayed. These scripts demonstrate tool calls and typed results.

```bash
uv pip install -e libs/agno openai yfinance ddgs
python cookbook/99_docs/agents/tools_by_role.py
python cookbook/99_docs/agents/stock_quote.py
python cookbook/99_docs/agents/review.py --plain
python cookbook/99_docs/agents/review.py
python cookbook/99_docs/agents/per_run_schema.py
```

- [Select tools at run time](tools_by_role.py). One agent resolves the desk from session state before each request. The markets desk can look up prices with yfinance. The news desk can search headlines with DuckDuckGo.
- [Check a quote](stock_quote.py). Inspect the typed ticker and price. A mismatched price raises an error and a missing price prints a message.
- [Compare plain and structured responses](review.py). Remove `--plain` to see a product ID, a sentiment label and a summary.
- [Change the schema per run](per_run_schema.py). The same agent classifies a review and extracts cities in separate requests.
