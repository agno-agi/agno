# bf16.ai

[bf16.ai](https://bf16.ai) serves verified 1M-context open-weight models behind an
[OpenAI-compatible Chat Completions API](https://bf16.ai/docs) with implicit
prompt caching, tool calling, structured JSON outputs, and strict Zero Data
Retention (ZDR). The Agno `BF16` class defaults to
`deepseek/deepseek-v4.1-flash-uncensored` and points at `https://api.bf16.ai/v1`.

## Models

Inspect the live public catalog at `GET https://api.bf16.ai/v1/models` (no
authentication required).

| Model ID | Context | Modalities | Reasoning |
| --- | --- | --- | --- |
| `deepseek/deepseek-v4.1-flash-uncensored` | 1M | Text | `none`, `low`, `high`, `max` |
| `deepseek/deepseek-v4.1-flash-uncensored-fast` | 1M | Text | `none`, `low`, `high`, `max` |
| `zai-org/glm-5.3-flash-uncensored` | 1M | Text, image | `low`, `high`, `max` |
| `zai-org/glm-5.3-uncensored` | 1M | Text | `low`, `high`, `max` |
| `moonshotai/kimi-k3.1-pro-uncensored` | 1M | Text, image | `low`, `high`, `max` |

Smart router aliases (`bf16/auto`, `bf16/auto:fast`, `bf16/auto:coding`,
`bf16/auto:reasoning`) are also available on the same endpoint.

## Get an API key

Sign in at [bf16.ai](https://bf16.ai), create an API key, and export it:

```shell
export BF16_API_KEY=***
```

## Examples

```shell
# Basic agent (sync, async, streaming)
.venvs/demo/bin/python cookbook/90_models/bf16/basic.py

# Create an agent from the "bf16:<model-id>" string shorthand
.venvs/demo/bin/python cookbook/90_models/bf16/string_model.py

# Structured output: return a typed Pydantic object
.venvs/demo/bin/python cookbook/90_models/bf16/structured_output.py

# Reasoning agent: solve a logic puzzle with reasoning_effort="high"
.venvs/demo/bin/python cookbook/90_models/bf16/reasoning_agent.py

# Tool use: local function calling
.venvs/demo/bin/python cookbook/90_models/bf16/tool_use.py
```
