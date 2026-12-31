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

## [Review a Supabase migration plan](supabase_schema.py)

Choose a disposable project with sample data. Set `SUPABASE_PROJECT_REF`, `SUPABASE_ACCESS_TOKEN` and `OPENAI_API_KEY` privately. The script connects to the hosted MCP endpoint and makes a paid model request before the prompt. Approval shares table metadata with the model.

The server receives the project reference and a read-only database scope. Only `list_tables` is available to the agent. Check the project and arguments. Press Enter to decline, or type `y` to get a plan for workshop signups. Compare the draft with your schema. This example cannot apply migrations or deploy functions.

```bash
uv pip install "agno[mcp]" openai
python cookbook/99_docs/tools/supabase_schema.py
```
