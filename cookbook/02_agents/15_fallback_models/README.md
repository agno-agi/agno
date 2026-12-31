# Fallback models

Start with [a workshop update](basic_fallback.py). Look for Room 8 and the unchanged 10 AM start. Run one script from the repository root in an activated environment. Set `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` and install both clients. Requests can incur charges. If the primary fails, the backup provider can receive the prompt, conversation and tool results. Only send data you can share with both.

```bash
uv pip install -e libs/agno openai anthropic
python cookbook/02_agents/15_fallback_models/basic_fallback.py
python cookbook/02_agents/15_fallback_models/error_specific_fallbacks.py
python cookbook/02_agents/15_fallback_models/mid_run_fallback.py
python cookbook/02_agents/15_fallback_models/fallback_callback.py
python cookbook/02_agents/15_fallback_models/sticky_fallback.py
```

A successful primary request returns its answer directly. You can try these examples with a healthy provider. A bad API key stops the request.

1. **Basic fallback** uses the first available backup after a retryable failure. Add a second backup to the list to define an order.
2. [Error-specific fallbacks](error_specific_fallbacks.py) try GPT-5.4 Mini before Sonnet on a rate limit. An oversized prompt goes straight to Sonnet. Check context capacity for your input when choosing the backup. Other retryable failures go to Haiku.
3. [Mid-run fallback](mid_run_fallback.py) looks up a workshop room. If the next model request fails, the backup can use the existing result. Use read-only tools or make repeated calls safe. The model can request a tool again.
4. The [callback example](fallback_callback.py) streams the reminder. After a successful fallback, the callback reports the failed model, error type and replacement. The callback stays silent on primary success.

5. [Sticky fallback](sticky_fallback.py) points the primary at a closed loopback port. Use a dummy OpenAI key for this exercise and a valid Anthropic key. Look for one callback on the first request. The second goes straight to Claude. The primary becomes eligible again after five minutes or when you clear the sticky fallback.

The [fallback tests](../../../libs/agno/tests/unit/test_fallback.py) exercise failures with simulated responses.
