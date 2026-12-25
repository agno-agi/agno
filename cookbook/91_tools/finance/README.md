# Finance tools

Use the same tool names and result formats with different market data providers. A provider's capabilities determine which functions the agent can call.

## Start with local prices

Install `agno` in an activated environment and run the [fictional price table](06_custom_provider.py) from the repository root. The default run needs no credentials. Check the two registered tools and the changes from the previous close. ACME rises by 1.15 USD and GLOBX falls by 1.60 USD. Change a closing price and try again.

```bash
python cookbook/91_tools/finance/06_custom_provider.py
```

## Choose a model example

Install `openai` and set `OPENAI_API_KEY`. The model receives your prompt and tool results. Requests can incur charges. Use public or fictional data and verify important figures against source records. Report and retrieval dates can differ.

- [Summarize the sample table](06_custom_provider.py) with `--summarize`. This sends the fictional data to OpenAI.
- [Build a brief](01_market_brief.py) with the seven standard Yahoo Finance tools. Check the timestamp and headline source.
- [Read a quarterly statement](02_financial_datasets.py) with Financial Datasets. The script prints the nine registered methods. Provider status checks for a configured key locally. It cannot verify credits or permissions.
- [Switch providers](03_swap_provider.py) with `--compare`. Yahoo Finance runs first. Financial Datasets runs second only with this flag. Compare the AAPL snapshots and check for differences in time, units and available fields.
- [Inspect filings and earnings](04_analyst_mode.py) with all eleven Yahoo Finance tools enabled. Distinguish scheduled earnings from reported results.
- [Run three questions concurrently](05_async.py) using one agent and a separate session ID for each ticker. This can increase cost and trigger rate limits. The Yahoo Finance adapter uses worker threads for synchronous data calls.

### Yahoo Finance

Install `yfinance`. These scripts select Yahoo explicitly. Yahoo data access through this package requires no additional key. Choose one command at a time.

```bash
python cookbook/91_tools/finance/01_market_brief.py
python cookbook/91_tools/finance/03_swap_provider.py
python cookbook/91_tools/finance/04_analyst_mode.py
python cookbook/91_tools/finance/05_async.py
```

### Financial Datasets

Install `httpx` and set `FINANCIAL_DATASETS_API_KEY`. [API calls can consume credits](https://financialdatasets.ai/pricing). The comparison also requires `yfinance` and runs two prompts.

```bash
python cookbook/91_tools/finance/02_financial_datasets.py
python cookbook/91_tools/finance/03_swap_provider.py --compare
```

### Custom provider

The in-process registration binds the provider ID to a factory. Only symbol search and quote lookup are available. Unknown symbols produce a structured error.

```bash
python cookbook/91_tools/finance/06_custom_provider.py --summarize
```

## Overview

Each tool has a synchronous and an asynchronous variant. The default column applies when the provider supports the tool.

| Tool | What it returns | Default |
|------|-----------------|---------|
| `search_symbols(query, limit)` | company name -> ticker matches | on |
| `get_quote(symbol)` | price, day change, OHLC, volume, market cap, 52-week range, `as_of` | on |
| `get_price_history(symbol, period, interval)` | OHLCV bars (`period` 1d..max, `interval` 1d/1wk/1mo) | on |
| `get_company_profile(symbol)` | name, description, sector, industry, exchange, location, employees | on |
| `get_key_metrics(symbol)` | market cap, P/E, PEG, P/B, P/S, EV/EBITDA, EPS, margins, growth, leverage | on |
| `get_news(symbol, limit)` | recent headlines with source, url, published_at | on |
| `get_analyst_recommendations(symbol)` | consensus, rating counts, price targets | on |
| `get_financials(symbol, statement, period, limit)` | income / balance_sheet / cash_flow by annual / quarterly / ttm | `all=True` or `financials=True` |
| `get_insider_trades(symbol, limit)` | insider buys, sells, grants | `all=True` or `insider_trades=True` |
| `get_earnings(symbol, limit)` | reported vs estimated EPS by period, upcoming dates | `all=True` or `earnings=True` |
| `get_sec_filings(symbol, form_type, limit)` | recent filings with links | `all=True` or `sec_filings=True` |

Every successful payload carries `provider` (which data source answered) and, where available, `as_of`. Errors come back as `{"error": "...", "symbol": "...", "provider": "..."}` so the script can surface a failed lookup.

## Providers

| Provider | `provider=` | Key | Serves | Notes |
|----------|-------------|-----|--------|-------|
| Yahoo Finance (`yfinance`) | `YFinance()` (default) or `"yfinance"` | none | all 11 tools | `pip install yfinance`. Check provider terms and rate limits. |
| financialdatasets.ai | `FinancialDatasets()` or `"financial_datasets"` | `FINANCIAL_DATASETS_API_KEY` | 9 tools (no `search_symbols`, no `get_analyst_recommendations`) | Install `httpx` and check your plan before running. |
| Your own | `FinanceProvider` subclass | - | whatever it declares | See [the sample provider](06_custom_provider.py). |

Providers live in `agno.tools.finance.providers` and are re-exported from `agno.tools.finance`. Pass an instance (recommended: constructor kwargs like `api_key`, `timeout`, `session` are explicit) or a registered id string (handy for env/config-driven setups). The toolkit registers only the tools the selected provider declares, so the model never sees a tool it cannot use.

## Configuration

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `provider` | `FinanceProvider \| str \| None` | `None` | Provider instance (e.g. `FinancialDatasets()`), registered id (`"financial_datasets"`), or None (`YFinance()` if `yfinance` is installed, else `FinancialDatasets()` if its key is set) |
| `search_symbols`, `quote`, `price_history`, `company_profile`, `key_metrics`, `news`, `analyst_recommendations` | `bool` | `True` | Market-brief tools |
| `financials`, `insider_trades`, `earnings`, `sec_filings` | `bool` | `False` | Analyst tools (larger payloads) |
| `all` | `bool` | `False` | Register every tool the provider supports |
| `instructions` / `add_instructions` | `str` / `bool` | generated / `True` | Toolkit instructions listing the registered tools and data-handling rules |
| `timeout` | `float` | provider default | Forwarded when the provider is built from an id / None |
| `include_tools`, `exclude_tools`, `cache_results`, ... | | | Standard `Toolkit` options |

## Use a provider directly

With `yfinance` installed, the provider can also fetch a public quote without calling a model. This makes a request to Yahoo Finance. The returned `as_of` is the adapter's retrieval time.

```python
from agno.tools.finance.providers import YFinance

quote = YFinance().get_quote("NVDA")
print(quote.price, quote.currency, quote.as_of)
```
