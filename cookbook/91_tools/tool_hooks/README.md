# Observe tool calls

Install `agno`, `openai` and `httpx` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges. The examples read public Hacker News stories.

### [Observe a streaming tool](pre_and_post_hooks.py)

Compare the sync and async calls. Each post-hook sees a generator before the first title appears. Change the limit on one agent and compare the number of titles.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_hooks/pre_and_post_hooks.py
```
