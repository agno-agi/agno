# DeepInfra Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `DEEPINFRA_API_KEY`

```shell
export DEEPINFRA_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/deepinfra/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/deepinfra/tool_use.py
```

### 6. Validate a JSON movie pitch

The agent asks for JSON. Pydantic checks the result against `MovieScript`. Look for a list of characters and a short plot. Change the setting and try again. Each request can incur charges.

```shell
python cookbook/90_models/deepinfra/json_output.py
```
