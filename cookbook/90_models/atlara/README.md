# Atlara Cookbook

> Note: Fork and clone this repository if needed.

Atlara serves open and frontier models through an OpenAI-compatible `/v1` API at `https://api.atlara.ai/v1`, with streaming and tool calling. The public model catalogue at `https://api.atlara.ai/v1/model-catalogue` lists every model id with its context window and prices, without an API key. Use `auto` as the model id to let Atlara pick a model for each request.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `ATLARA_API_KEY`

Create a key under **API Keys** in the [Atlara dashboard](https://cloud.atlara.ai).

```shell
export ATLARA_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai agno
```

### 4. Run the basic Agent

```shell
python cookbook/90_models/atlara/basic.py
```

### 5. Run an Agent with a tool

```shell
python cookbook/90_models/atlara/tool_use.py
```

You can also use the string syntax:

```python
from agno.agent import Agent

agent = Agent(model="atlara:DeepSeek-V4.1-Flash")
```
