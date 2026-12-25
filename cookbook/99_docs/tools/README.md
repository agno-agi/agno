# Tools in the guides

## Run a tool example

From the repository root, install `agno` and `openai` and set `OPENAI_API_KEY`. Model calls can incur charges. These examples use fictional records.

### [Track a sample order](order_status.py)

Look up a delivery date with one Python function. The order should arrive on Friday. Change the ID to ORD-000 to try the missing-order path.

```bash
python cookbook/99_docs/tools/order_status.py
```

### [Build a library toolkit](library_toolkit.py)

Share one catalog across two methods and register a synchronous and an asynchronous lookup under one name. Look for the two lookup labels, two copies of The Secret Garden and no available copies of Treasure Island. Change the counts and run again.

```bash
python cookbook/99_docs/tools/library_toolkit.py
```

## More tool examples

Install `sqlalchemy` for examples that use a database.

### [Read the calling agent's model](agent_parameter.py)

The tool needs an Agent instance. Agno supplies it when the model requests the tool. Inspect the returned model ID.

```bash
.venvs/demo/bin/python cookbook/99_docs/tools/agent_parameter.py
```

### [Stop at a threshold](stop_at_limit.py)

Check 150 against the limit of 100, then change it to 100. The tool result explains the decision in both cases.

```bash
.venvs/demo/bin/python cookbook/99_docs/tools/stop_at_limit.py
```

### [Replace a team's tools](replace_team_tools.py)

The leader starts with a calculator. After set_tools it can read a fictional quote and share count, then pass both to its reporter. Look for $12 and 40 shares.

```bash
.venvs/demo/bin/python cookbook/99_docs/tools/replace_team_tools.py
```

### [Approve a cached lookup](confirm_headlines.py)

Hacker News is queried only after approval. Answer y twice to compare the two requests. The lookup runs once and the second approval reuses the temporary cache. Press Enter to decline. The cache disappears on exit.

```bash
.venvs/demo/bin/python cookbook/99_docs/tools/confirm_headlines.py
```
