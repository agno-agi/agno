# Cloudflare AI Gateway

Use a Workers AI model through Cloudflare's OpenAI-compatible gateway. Set `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` for an account with access to AI Gateway and Workers AI. Requests can incur charges. Set `CLOUDFLARE_AI_GATEWAY_ID` to use an existing gateway. Otherwise the first request can create the `default` gateway.

Agno's Cloudflare adapter uses `/compat/chat/completions`. Cloudflare [marks this endpoint deprecated for single-model requests](https://developers.cloudflare.com/ai-gateway/usage/chat-completion/). These examples cover the existing adapter and its route syntax. See [Cloudflare's REST API guide](https://developers.cloudflare.com/ai-gateway/usage/rest-api/) for new direct integrations.

## Ask Llama for a story

Run from the Agno repository root with a virtual environment active.

```sh
uv pip install -U agno openai
python cookbook/90_models/cloudflare/basic.py --stream
```

[Basic](basic.py) asks for a two-sentence mystery. Try a different setting. Remove `--stream` to wait for a complete answer or add `--async` to use the asynchronous client.

## Switch models

[Switch model](switch_model.py) asks for a five-word greeting in one request. Use one route per invocation.

```sh
python cookbook/90_models/cloudflare/switch_model.py --route binding
```

| Route | How the example selects a model |
| --- | --- |
| `default` | `Cloudflare()` selects the adapter's default Llama model. |
| `binding` | A [Workers AI catalog ID](https://developers.cloudflare.com/workers-ai/models/) such as `@cf/google/gemma-4-26b-a4b-it`. Agno adds `workers-ai/`. |
| `full` | Supply the complete `workers-ai/@cf/google/gemma-4-26b-a4b-it` route. |
| `string` | Pass `cloudflare:@cf/google/gemma-4-26b-a4b-it` to the agent. |

The last three choices resolve to the same Gemma route. If a request returns a model error, check the exact binding in the catalog. For Google's Gemini API, configure a vendor key in the gateway dashboard and select a supported `google/...` route. To configure fallbacks use a [dynamic route](https://developers.cloudflare.com/ai-gateway/features/dynamic-routing/) with `id="dynamic/your-route"`.

## Search and validate

[Search](tool_use.py) uses GLM 4.7 Flash. The search provider receives the query and the model can receive results in a follow-up request. Check the publication date against the linked source. This example accepts the same flags as the basic script.

```sh
uv pip install ddgs
python cookbook/90_models/cloudflare/tool_use.py --async --stream
```

[Structured output](structured_output.py) uses Gemma for two requests. Compare the movie pitch returned in JSON object mode with the result of sending JSON Schema. The script validates both with Pydantic. Model support can vary.

```sh
python cookbook/90_models/cloudflare/structured_output.py
```
