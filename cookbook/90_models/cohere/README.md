# Cohere Cookbook

Run these examples from the repository root. Replace the API key placeholder with your own value.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `CO_API_KEY`

```shell
export CO_API_KEY="your-api-key"
```

### 3. Install libraries

```shell
uv pip install -U cohere ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/cohere/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/cohere/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/cohere/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/cohere/db.py
```

### 8. Run Agent that uses knowledge

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/cohere/knowledge.py
```

### 9. Run Agent that uses memory

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/cohere/memory.py
```

### 10. Identify a bridge

Command A Vision receives a Wikimedia photo and identifies the bridge. Check the two clues against the image. Model requests can incur charges.

```shell
python cookbook/90_models/cohere/image_agent.py
```
