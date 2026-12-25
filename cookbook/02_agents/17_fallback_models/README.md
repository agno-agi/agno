# Fallback models

Run one script from the repository root. Set `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` and install both clients. Requests can incur charges. If the primary fails, the backup provider can receive the prompt, conversation and tool results. Only send data you can share with both.

```bash
uv pip install -e libs/agno openai anthropic
python cookbook/02_agents/17_fallback_models/01_basic_fallback.py
python cookbook/02_agents/17_fallback_models/02_error_specific_fallbacks.py
python cookbook/02_agents/17_fallback_models/03_mid_run_fallback.py
python cookbook/02_agents/17_fallback_models/04_fallback_callback.py
```

A successful primary request returns its answer directly. You can try these examples with a healthy provider. A bad API key stops the request.

1. **Basic fallback** uses the first available backup after a retryable failure. Add a second backup to the list to define an order.
2. **Error-specific fallbacks** give rate limits and context overflow their own lists. Check context capacity for your input when choosing the backup. The general list handles other retryable failures.
3. **Mid-run fallback** looks up a workshop room. If the next model request fails, the backup can use the existing result. Use read-only tools or make repeated calls safe. The model can request a tool again.
4. **Callback** streams the reminder. After a successful fallback, the callback reports the failed model, error type and replacement. The callback stays silent on primary success.

The [fallback tests](../../../libs/agno/tests/unit/test_fallback.py) exercise failures with simulated responses.
