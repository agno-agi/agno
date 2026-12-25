# Ramp Router

[Ramp Router](https://router.com) routes Responses API requests to upstream models. Use an API key with access to the chosen models. Requests can incur charges. Run these commands from the repository root.

```bash
uv pip install agno openai ddgs
export RAMP_ROUTER_API_KEY="your-api-key"
python cookbook/90_models/ramp/basic.py
```

Run one prompt at a time. Add `--stream` to see the answer arrive, `--async` for the asynchronous client or both for async streaming. [Basic](basic.py) also accepts `--shorthand` to select the provider with a model string.

## Try a fallback or search

[Fallback](fallback.py) streams a haiku using an ordered list of three candidates. The request sets a 30-second stream idle timeout and attributes usage to the platform team. Check your account’s catalog IDs and metadata before running. A successful response alone cannot show which candidates the service tried.

[Tool use](tool_use.py) supports the same streaming and async flags as the story. Web search can send queries to third parties and lead to additional model requests. Verify the dates and links for the stories from France.

```bash
python cookbook/90_models/ramp/fallback.py
python cookbook/90_models/ramp/tool_use.py --stream
```

## Router specifics

- Model ids are account-scoped. `GET https://api.router.com/v1/models` lists the ones your key
  can reach, along with each one's context window, capabilities and price.
- `models=[...]` routes across candidates instead of picking one. Entries are the `catalog_id`
  values from that listing (`openai:gpt-5-nano`), optionally suffixed with a service tier.
  See `fallback.py`.
- `metadata={...}` is stored with the request and is how you attribute spend in the dashboard.
- `allow_flex_tier` only applies to a single `model`, so it cannot be combined with `models`.
- `background=True` is not supported: Router queues the generation but serves no endpoint to
  read it back.
- For streaming, `timeout_before_headers` sets the startup deadline and `provider_timeout`
  sets the idle deadline. Router can [try another candidate](https://docs.router.com/guides/fallbacks)
  before the stream starts. Once text begins arriving, a failure ends the stream.
- Reasoning efforts are per-model and wider than OpenAI's. Values outside
  `minimal`/`low`/`medium`/`high` go through `reasoning={"effort": ...}`.
- `temperature` and `top_p` are rejected by reasoning models, so leave them unset unless the
  model you picked accepts them.
