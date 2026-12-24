# LangDB Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Configure your project

Use the exact ID of a model with tool calling enabled in your project for `web_search.py`, `data_analyst.py` and `finance_agent.py`. Agno adds the project ID and `/v1` to the host. Requests can incur charges.

```shell
export LANGDB_API_KEY="your-api-key"
export LANGDB_PROJECT_ID="your-project-id"
export LANGDB_API_BASE_URL="https://api.langdb.ai"
export LANGDB_MODEL_ID="your-enabled-tool-capable-model"
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb yfinance agno
```

### 4. Run Agent without Tools

```shell
python cookbook/90_models/langdb/basic.py
```

### 5. Run Agent with Tools

- Yahoo Finance without streaming

```shell
python cookbook/90_models/langdb/agent.py
```

Search for two recent headlines from France. Check the dates and links returned by the search tool.

```shell
python cookbook/90_models/langdb/web_search.py
```

The data analyst uses a temporary DuckDB connection with external file access disabled. LangDB receives the query and sample results. Requests can incur charges. Look for an average rating of 8 and one film above it. Change a rating and compare the answer.

```shell
python cookbook/90_models/langdb/data_analyst.py
```

Fetch TSLA fundamentals from Yahoo Finance. Check that missing fields appear as unavailable. Try another ticker.

```shell
python cookbook/90_models/langdb/finance_agent.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/langdb/structured_output.py
```

