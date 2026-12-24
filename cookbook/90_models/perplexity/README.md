# Perplexity Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `PERPLEXITY_API_KEY`

```shell
export PERPLEXITY_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/perplexity/basic.py
```

### 5. Search for recent headlines

Sonar Pro handles the search in the provider request. Requests can incur charges. Compare the two publication dates and check the source links, then try another country.

```shell
python cookbook/90_models/perplexity/web_search.py
```

### 6. Run Agent with Knowledge

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/perplexity/knowledge.py
```

### Decisions API

Ask typed questions and get probabilities back with Perplexity's Decisions API.

```shell
python cookbook/90_models/perplexity/decisions.py
```

Run an Agent on Perplexity's Decisions API, filling an `output_schema`:

```shell
python cookbook/90_models/perplexity/decisions_agent.py
```

## Memory across sessions

Set `PERPLEXITY_API_KEY` for chat and summaries and `OPENAI_API_KEY` for memory extraction. Sonar answers the user. A separate OpenAI model receives the conversation and calls the tools that write memories. Both services can incur charges. Look for a saved lunch preference before the dinner suggestion. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy openai
python cookbook/90_models/perplexity/memory.py
```
