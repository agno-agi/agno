# Mistral Cookbook

Run these examples from the repository root. Replace the API key placeholder with your own value.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `MISTRAL_API_KEY`

```shell
export MISTRAL_API_KEY="your-api-key"
```

### 3. Install libraries

```shell
uv pip install -U "mistralai>=2.0.0" "httpx2!=2.16.1" ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/mistral/basic.py
```

### 5. Run Agent with Tools

- Custom tool

```shell
python cookbook/90_models/mistral/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/mistral/structured_output.py
```

### 7. Run Agent that uses memory

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/mistral/memory.py
```

### 8. Check sources and validate a profile

Both examples send queries to a web search service. Model requests may incur charges. Check the dates in the Mistral Small news summary. The second example validates a name and description with Pydantic. Verify the facts against the company website.

```shell
python cookbook/90_models/mistral/mistral_small.py
python cookbook/90_models/mistral/structured_output_with_tool_use.py
```

### 9. Compare workflow diagrams

Run from the repository root. The example sends two PNGs from `cookbook/04_workflows/assets` to Ministral 14B. Compare the answer with the arrows in each diagram.

```shell
python cookbook/90_models/mistral/image_compare_agent.py
```
