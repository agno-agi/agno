# Tools in the guides

Install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Run from the repository root. Model calls can incur charges.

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
