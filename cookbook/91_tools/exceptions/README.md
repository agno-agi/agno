# Retry or stop a tool call

The three examples use an in-memory SQLite database. Each launch starts with an empty shopping list. No purchases are made. The model chooses how to call the tools. A retry passes feedback within the current run. Stopping ends the model loop once the current batch finishes.

Install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges.

### [Request one more ingredient](retry_tool_call.py)

The tool adds each item before checking the list. Watch the remaining count fall from two to one. Change the ingredients and compare the saved list.

```bash
.venvs/demo/bin/python cookbook/91_tools/exceptions/retry_tool_call.py
```

### [Retry from a post-hook](retry_tool_call_from_post_hook.py)

The tool saves the item and the hook checks the list after each call. Compare this with raising the exception inside the tool.

```bash
.venvs/demo/bin/python cookbook/91_tools/exceptions/retry_tool_call_from_post_hook.py
```

### [Stop with a partial list](stop_agent_exception.py)

The tool saves milk, then stops so the shopper can decide what else to add. Look for COMPLETED, the tool result and the saved item. A stopped run can have no final model text.

```bash
.venvs/demo/bin/python cookbook/91_tools/exceptions/stop_agent_exception.py
```
