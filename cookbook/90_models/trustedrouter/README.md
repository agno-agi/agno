# TrustedRouter

Set `TRUSTEDROUTER_API_KEY` and check access to the default `trustedrouter/zdr` route. Model requests can incur charges. Run from the repository root.

```bash
uv pip install agno openai ddgs
export TRUSTEDROUTER_API_KEY="your-api-key"
python cookbook/90_models/trustedrouter/basic.py
```

Run one prompt at a time. Add `--stream` to see the answer arrive, `--async` for the asynchronous client or both for async streaming. Check that [the story](basic.py) has two sentences, then change the setting.

## Use a search tool

[Tool use](tool_use.py) supports the same flags. Web search can send queries to third parties and lead to additional model requests. Verify the dates and links for the stories from France.

```bash
python cookbook/90_models/trustedrouter/tool_use.py --stream
```
