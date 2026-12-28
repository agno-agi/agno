# Y-API

Set [YAPI_API_KEY](https://y-api.bestvirtualgoods.com/app/keys) in your shell. The examples use `deepseek/deepseek-v4-flash` through Y-API’s OpenAI-compatible endpoint. Check model access and pricing before running either command from the repository root in an active Python environment.

## Explain a concept

```bash
uv pip install agno openai
python cookbook/90_models/yapi/basic.py
```

Look for a concrete example of quantum computing. Change the prompt to ask about a topic you know. Add `--stream` to see the answer as it arrives, `--async` to use the async client or both flags together.

## Check a recent claim

```bash
uv pip install ddgs
python cookbook/90_models/yapi/tool_use.py --stream
```

The agent can send queries to a search provider and make additional paid model requests. Check the dates on both sources and whether they support the claims in the answer.

## Choose a model

Y-API uses organization-prefixed IDs. Keep the prefix when choosing a model from the [catalog](https://y-api.bestvirtualgoods.com/models). For GPT-5.6 and GPT-6 Astra routes that require an explicit reasoning effort with tools, set `reasoning_effort="low"` on the model.

## Resources

- [Website](https://y-api.bestvirtualgoods.com)
- [Documentation](https://y-api.bestvirtualgoods.com/docs)
- [Model List](https://y-api.bestvirtualgoods.com/models)
- [Pricing](https://y-api.bestvirtualgoods.com/pricing)
- [Get API Key](https://y-api.bestvirtualgoods.com/app/keys)

### API reference

- **Base URL**: `https://api.y-api.bestvirtualgoods.com/v1`
- **Models Endpoint**: `https://api.y-api.bestvirtualgoods.com/v1/models`
