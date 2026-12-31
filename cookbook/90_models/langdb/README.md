# LangDB

Run the examples from the Agno repository root with a virtual environment active. Set `LANGDB_API_KEY` and `LANGDB_PROJECT_ID` for your project. Replace the placeholder below with an enabled model. The adapter appends your project ID and `/v1` to the host. Requests can incur charges.

```sh
export LANGDB_API_BASE_URL="https://api.langdb.ai"
export LANGDB_MODEL_ID="your-enabled-model"
uv pip install -U agno openai
python cookbook/90_models/langdb/basic.py
```

Look for a two-sentence mystery. Run [basic.py](basic.py) with `--stream` to watch the story arrive.

## Use a tool

Select a tool-capable model in `LANGDB_MODEL_ID`. A tool result goes back to the model and can trigger another paid request.

[Data analysis](data_analyst.py) runs queries on three sample rows in memory. DuckDB blocks external file access. LangDB receives the query context and results. Check for an average rating of 8 and one film above it. Change a rating to see what happens.

```sh
uv pip install duckdb
python cookbook/90_models/langdb/data_analyst.py
```

[Web search](web_search.py) sends a query to external search services. Check the dates and links for two recent headlines from France.

```sh
uv pip install ddgs
python cookbook/90_models/langdb/web_search.py
```

The finance scripts request public Yahoo Finance data. Quotes can be delayed. [Compare quotes](agent.py) for NVDA and TSLA, then check the [fundamentals](finance_agent.py) for TSLA. Verify the ticker and any missing values. Remove `--stream` from the first command to wait for the complete table.

```sh
uv pip install yfinance
python cookbook/90_models/langdb/agent.py --stream
python cookbook/90_models/langdb/finance_agent.py
```

## Compare output formats

[Structured output](structured_output.py) makes two calls to the same model. Use a model that accepts both JSON object and JSON Schema formats. Compare the characters and plot in the two validated answers.

```sh
python cookbook/90_models/langdb/structured_output.py
```

[Retry](retry.py) takes the model ID as an argument. A retryable error can trigger three more attempts. The script disables SDK retries. Add `--no-retries` to disable Agno retries.

```sh
python cookbook/90_models/langdb/retry.py "$LANGDB_MODEL_ID"
```
