# SpicyAPI

[SpicyAPI](https://spicyapi.ai) provides an OpenAI-compatible Chat Completions endpoint at
`https://api.spicyapi.ai/v1` covering models from DeepSeek, OpenAI, Anthropic, Google, Qwen,
GLM, xAI, and more behind one pay-as-you-go USD API key.

## Setup

Create an API key in the console ([spicyapi.ai/console/keys](https://spicyapi.ai/console/keys))
and export it:

```shell
export SPICY_API_KEY="sk-spicy-..."
```

Chat model IDs use the `publisher/model/chat` format from the live catalog
([spicyapi.ai/models](https://spicyapi.ai/models)), for example:

- `deepseek/v4.1-flash/chat` (default)
- `openai/gpt-5.4/chat`
- `anthropic/claude-sonnet-5.6/chat`
- `google/gemini-3.8-flash/chat`
- `zai/glm-5.4/chat`

## Examples

```shell
# Basic sync / streaming agent
python cookbook/90_models/spicyapi/basic.py

# Tool calling with a local function
python cookbook/90_models/spicyapi/tool_use.py

# Structured output with a Pydantic model
python cookbook/90_models/spicyapi/structured_output.py
```

## Links

- [Website](https://spicyapi.ai)
- [Model Catalog](https://spicyapi.ai/models)
- [OpenAI Migration Guide](https://docs.spicyapi.ai/docs/migrate-from-openai)
- [API Keys Console](https://spicyapi.ai/console/keys)
