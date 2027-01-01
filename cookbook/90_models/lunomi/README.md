# Lunomi

[Lunomi](https://lunomi.io/) provides an OpenAI-compatible inference API at
`https://api.lunomi.io/v1` with 1M context, automatic per-account prefix
caching, tool calling, structured outputs, and Zero Data Retention.

See the [Lunomi API documentation](https://lunomi.io/docs) for details.

## Models

| Model ID | Context | Max Output | Reasoning |
| --- | --- | --- | --- |
| `deepseek-v4.1-flash-uncensored` | 1M | 32K | Supported (`reasoning_content`) |
| `deepseek-v4.1-flash-uncensored-nothink` | 1M | 32K | Direct non-thinking variant |
| `qwen4-35b-a3b-uncensored` | 1M | 32K | Supported (`reasoning_content`) |
| `qwen4-35b-a3b-uncensored-nothink` | 1M | 32K | Direct non-thinking variant |

## Setup

```bash
export LUNOMI_API_KEY="your-api-key"
```

```python
from agno.agent import Agent
from agno.models.lunomi import Lunomi

agent = Agent(model=Lunomi(id="deepseek-v4.1-flash-uncensored"))
agent.print_response("Explain how prefix caching lowers agent loop latency.")
```

String shorthand is also supported:

```python
agent = Agent(model="lunomi:deepseek-v4.1-flash-uncensored")
```
