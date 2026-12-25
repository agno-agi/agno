# Observe tool calls

From the repository root, activate your environment, install `agno openai` and set `OPENAI_API_KEY`. Model requests can incur charges.

### [Read message history](message_history_in_hooks.py)

Watch the message counts before and after a fictional weather lookup. The counts can match. The post-hook sees `fc.result` before the tool reply is appended to the current run.

```bash
python cookbook/91_tools/tool_hooks/message_history_in_hooks.py
```

### [Wrap a tool call](tool_hook.py)

Install `ddgs`. A public web search sends a query to third parties and returns results to OpenAI. Watch for the start and finish messages. The hook must return the tool result. Add `--async` to run the asynchronous version. Verify the release on the official site.

```bash
python cookbook/91_tools/tool_hooks/tool_hook.py
```

### [Observe a streaming tool](pre_and_post_hooks.py)

Install `httpx` for this example. Both runs read public Hacker News stories.

Compare the sync and async calls. Each post-hook sees a generator before the first title appears. Change the limit on one agent and compare the number of titles.

```bash
.venvs/demo/bin/python cookbook/91_tools/tool_hooks/pre_and_post_hooks.py
```
