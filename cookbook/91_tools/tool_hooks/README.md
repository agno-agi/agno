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

## Use hooks with a toolkit

The next two examples use fictional customer records. The model sees the prompt and the tool result. Run one command at a time.

### [Check an ID and filter the result](tool_hook_in_toolkit.py)

```bash
python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit.py
python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit.py --preview-delete --customer 123
```

The first hook checks the ID before the tool runs. The second removes the name from the lookup result for customer 456. Look for the ID and the Basic plan. For customer 123, the first hook stops the call before the second hook runs.

Try `--preview-delete` with customer 456. The second hook passes the plain text through unchanged. Neither command changes any records. Add `--async` to try the same checks with an asynchronous hook.

### [Resolve a customer from session state](tool_hook_in_toolkit_with_state.py)

```bash
python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit_with_state.py
python cookbook/91_tools/tool_hooks/tool_hook_in_toolkit_with_state.py --customer 789
```

The model supplies an ID. The first hook replaces it with a profile from session state. The next prints the tool name before and after the lookup. Customer 456 has eight Team seats. Try customer 123 for two Basic seats. The missing ID 789 stops the call before either trace message appears.
