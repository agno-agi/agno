# Together Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `TOGETHER_API_KEY`

```shell
export TOGETHER_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U together openai ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/together/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search
```shell
python cookbook/90_models/together/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/together/structured_output.py
```

### 7. Read a local receipt image

Set `TOGETHER_VISION_MODEL_ID` to a vision model available to your account. Each command below sends the bundled receipt to Together and can incur charges. Compare the total in both requests, then try splitting it among more diners.

```shell
python cookbook/90_models/together/image_agent.py
```

### 8. Read the same receipt from image bytes

```shell
python cookbook/90_models/together/image_agent_bytes.py
```

### 9. Split the receipt total in a follow-up question

```shell
python cookbook/90_models/together/image_agent_with_memory.py
```
