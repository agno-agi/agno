# AI/ML API Cookbook

### AI/ML API provides 300+ AI models including Deepseek, Gemini, ChatGPT. The models run at enterprise-grade rate limits and uptimes.

#### You can check provider docs [_here_](https://docs.aimlapi.com/?utm_source=agno&utm_medium=github&utm_campaign=integration)
#### And models overview is [_here_](https://aimlapi.com/models/?utm_source=agno&utm_medium=github&utm_campaign=integration)

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `AIMLAPI_API_KEY`

```shell
export AIMLAPI_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/aimlapi/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/aimlapi/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/aimlapi/structured_output.py
```


### Attribution headers

Every request sends a small, fixed set of analytics headers (`HTTP-Referer`, `X-Title`,
`X-AIMLAPI-Partner-ID`, `X-AIMLAPI-Source`) so AI/ML API can attribute traffic to Agno.
They carry no user data and do not affect routing, model selection or billing. Inspect
them via `agno.models.aimlapi.AIMLAPI_HEADERS`, and override any of them per-model:

```python
from agno.models.aimlapi import AIMLAPI

model = AIMLAPI(id="gpt-5.6-luna", default_headers={"X-Title": "My App"})
```

## Follow up on an image

The first turn sends a sample receipt to the model. The follow-up uses the chat history in a temporary SQLite database.

```shell
uv pip install sqlalchemy
python cookbook/90_models/aimlapi/image_agent_with_memory.py
```
