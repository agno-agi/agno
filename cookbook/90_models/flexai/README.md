# FlexAI

Set [FLEXAI_API_KEY](https://platform.flex.ai) in your shell. The examples use `DeepSeek-V4-Flash-0731` through FlexAI’s OpenAI-compatible endpoint. Check model access and pricing before running either command from the repository root in an active Python environment.

## Explain a concept

```bash
uv pip install agno openai
python cookbook/90_models/flexai/basic.py
```

Look for a concrete example of quantum computing. Change the prompt to ask about a topic you know. Add `--stream` to see the answer as it arrives, `--async` to use the async client or both flags together.

## Check a recent claim

```bash
uv pip install ddgs
python cookbook/90_models/flexai/tool_use.py --stream
```

The agent can send queries to a search provider and make additional paid model requests. Check the dates on both sources and whether they support the claims in the answer.

## Choose a model

FlexAI uses the model name as served. Keep the capitalization and version suffix when choosing a model from the [catalog](https://flex.ai/models). For reasoning models, look for `reasoning_content` in the provider response. Check the [OpenAI compatibility guide](https://docs.flex.ai/inference-api/reference/openai-compatibility) before adding options such as `verbosity` or requesting multiple completions.

## Resources

- [Website](https://flex.ai)
- [Documentation](https://docs.flex.ai/inference-api/quickstart)
- [OpenAI Compatibility](https://docs.flex.ai/inference-api/reference/openai-compatibility)
- [Model List](https://flex.ai/models)
- [Pricing](https://flex.ai/pricing)
- [Get API Key](https://platform.flex.ai)

### API reference

- **Base URL**: `https://api.flex.ai/v1`
- **Models Endpoint**: `https://api.flex.ai/v1/models`
