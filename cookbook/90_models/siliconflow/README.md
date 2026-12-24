# Siliconflow Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Match your API key to the endpoint

[Basic](basic.py) and [structured output](structured_output.py) use the adapter’s default `api.siliconflow.cn` endpoint. The [tool example](tool_use.py) uses `api.siliconflow.com` for a global account. Use separate shells or change the key before switching endpoints.

```shell
export SILICONFLOW_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/siliconflow/basic.py
```

### 5. Run Agent with Tools

Use a [global account](https://cloud.siliconflow.com) key for this example. Set `SILICONFLOW_MODEL_ID` to an enabled model that supports function calling. The agent can request up to three search results through DDGS. Hosted requests can incur charges. Compare the answer with the linked Python release page, then try another version.

```shell
export SILICONFLOW_MODEL_ID="your-global-tool-model"
python cookbook/90_models/siliconflow/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/siliconflow/structured_output.py
```
