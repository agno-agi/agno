# AI/ML API

Create an [AI/ML API key](https://aimlapi.com/) and set `AIMLAPI_API_KEY`. Check the [model catalog](https://docs.aimlapi.com/api-references/model-database) for account access, pricing and model support. The gateway receives the inputs and requests can incur charges.

Run from the Agno repository root in an active Python environment.

## Explain a concept

[Basic](basic.py) streams a two-sentence explanation of how a massive star can become a black hole. It selects the [GPT-5.2 route](https://docs.aimlapi.com/api-references/text-models-llm/openai/gpt-5.2).

```bash
uv pip install -U agno openai
python cookbook/90_models/aimlapi/basic.py
```

Change the topic or add `--buffered` to wait for the complete reply. Add `--async` to either mode for the asynchronous client.

## Validate JSON

[Structured output](structured_output.py) asks the same route for a movie script in JSON object mode. Agno validates it against `MovieScript`. Check the characters, setting and ending.

```bash
python cookbook/90_models/aimlapi/structured_output.py
```

## Search the web

[Search](tool_use.py) needs tool calling on `gpt-5.6-luna`. The search service receives a query and the agent can send results back to the model for another paid request. Check the date and article URL. The same flags as the basic example work here.

```bash
uv pip install ddgs
python cookbook/90_models/aimlapi/tool_use.py --async
```

## Read a receipt

Confirm that the account supports image input on `gpt-5.6-luna`. Both examples send a sample receipt to the provider. Only use images you can share.

- [Single question](image_agent.py) extracts prices and the total. Compare them with the original.
- [Follow-up](image_agent_with_memory.py) uses a temporary SQLite session and two requests. The second request includes the receipt again through history. Check which item was most expensive.

```bash
uv pip install sqlalchemy
python cookbook/90_models/aimlapi/image_agent.py
python cookbook/90_models/aimlapi/image_agent_with_memory.py
```

## Limit retries

[Retry](retry.py) asks for a workshop title. The SDK retry count is zero so only Agno schedules retries. A transient failure can trigger up to three more attempts. Add `--no-retries` to make one client attempt. Gateway policies can still apply.

```bash
python cookbook/90_models/aimlapi/retry.py openai/gpt-5-2
```

## Request attribution

The adapter adds `HTTP-Referer`, `X-Title`, `X-AIMLAPI-Partner-ID` and `X-AIMLAPI-Source` to identify traffic from Agno. Inspect the fixed values through `agno.models.aimlapi.AIMLAPI_HEADERS`. Override individual headers with `default_headers` on the model.
