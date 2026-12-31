# OpenRouter Chat

Set `OPENROUTER_API_KEY` and check access to the models in each example. Hosted requests can incur charges. Run from the repository root.

## Write a story with Chat Completions

Use a provider-qualified ID such as `openai/gpt-5-mini` from the [OpenRouter catalog](https://openrouter.ai/models). The default streams a single story. Use `--async` for the asynchronous client, `--no-stream` for a complete reply, or both. Change the setting and compare the ending.

```sh
uv pip install -e libs/agno openai
python cookbook/90_models/openrouter/chat/basic.py
```

## Search with a chat model

[Web search](tool_use.py) streams one answer using a provider-qualified model ID. Add `--async` for the asynchronous client. Search queries can go to external services and lead to more model calls. Check the dates and links for the two stories from France.

```sh
uv pip install ddgs
python cookbook/90_models/openrouter/chat/tool_use.py
```

## Route across models

```sh
python cookbook/90_models/openrouter/chat/dynamic_model_router.py
```

[Dynamic routing](dynamic_model_router.py) sends one request with a primary model and two fallback choices. The provider decides which model serves the request. Try a different order and inspect the provider’s request log. A successful poem alone does not show whether a fallback was used.

## Save an illustration

[Image generation](image_generation.py) requests a caption and an image from an image-capable model. Image generation can cost extra. The script prints the caption when present and saves the returned image to a fresh file in your system temporary directory. The file remains after exit.

```sh
python cookbook/90_models/openrouter/chat/image_generation.py
```

Try another illustration style, or [compare with the Responses API](../responses/README.md).

## Limit retries

OpenRouter may apply its own routing policy. The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/openrouter/chat/retry.py openai/gpt-5-mini
```
