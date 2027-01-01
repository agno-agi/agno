# Inference.net

[Inference.net](https://inference.net) serves open-weight models through an OpenAI-compatible Chat Completions API at `https://api.inference.net/v1`.
The `InferenceNet` model class defaults to `deepseek-v4.1-flash-1017`.

## Models

See the [model catalog](https://inference.net/models/) for the full list of live model IDs. Examples:

| Model ID | Description |
|:---------|:------------|
| `deepseek-v4.1-flash-1017` | Fast open-weight reasoning and tool-calling model (default) |
| `glm-5.3` | Open-weight reasoning and tool-calling model |
| `moonshotai/kimi-k3.1-pro` | Long-context open-weight model with vision and tool support |
| `inference-net/schematron-v2-turbo` | Structured HTML and text extraction model |

## Setup

Create an API key at [inference.net/dashboard/api-keys](https://inference.net/dashboard/api-keys) (see the [API quickstart](https://inference.net/docs/api/quickstart/)) and export it:

```bash
export INFERENCE_API_KEY=***
```

## Examples

```bash
# Basic agent (sync, streaming, async)
.venvs/demo/bin/python cookbook/90_models/inference_net/basic.py

# String shorthand ("inference-net:<model-id>")
.venvs/demo/bin/python cookbook/90_models/inference_net/string_model.py

# Structured output with Pydantic
.venvs/demo/bin/python cookbook/90_models/inference_net/structured_output.py

# Local tool calling
.venvs/demo/bin/python cookbook/90_models/inference_net/tool_use.py
```
