# Vuto

Use [Vuto 2](https://vuto.ai/developers) (`vuto-2`, 524k context, OpenAI-compatible API) with Agno.

## Setup

1. Create an API key at [https://vuto.ai/console/keys](https://vuto.ai/console/keys).
2. Export your key:

```bash
export VUTO_API_KEY="your-api-key"
```

## Examples

- `basic.py`: Basic agent response with `Vuto(id="vuto-2")`.
- `tool_use.py`: Agent with Python function tool calling.
