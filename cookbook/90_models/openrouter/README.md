# OpenRouter

Set `OPENROUTER_API_KEY` and check your access to the models in the [OpenRouter catalog](https://openrouter.ai/models). Run one example at a time from the repository root in an active Python environment. Hosted requests can incur charges.

## Stream a story with Chat Completions

```bash
uv pip install agno openai
python cookbook/90_models/openrouter/chat/basic.py
```

Look for a two-sentence ghost story set in a railway station. Add `--no-stream` for a complete answer or `--async` to use the async client. The [Chat guide](chat/) also covers [tools](chat/tool_use.py), [structured output](chat/structured_output.py) and [dynamic routing](chat/dynamic_model_router.py).

## Solve a scheduling question with Responses

```bash
python cookbook/90_models/openrouter/responses/basic.py
```

The example enables reasoning and asks when a 45-minute meeting started. Check the answer against 13:35. Try changing the end time, then compare with the [streaming example](responses/stream.py).

See the [Responses guide](responses/) for [tools](responses/tool_use.py), [structured output](responses/structured_output.py) and [fallback models](responses/fallback.py).
