# In-memory storage

Sessions live in this Python process. Restarting loses the data. Use a file or database backend when separate processes need to share state.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/in_memory/in_memory_storage_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

## Examples

- [in_memory_storage_for_agent.py](in_memory_storage_for_agent.py) — Recall a travel plan across two calls and read its session from memory.
- [in_memory_storage_for_team.py](in_memory_storage_for_team.py) — Save a structured team briefing in memory and read the session back.
- [in_memory_storage_for_workflow.py](in_memory_storage_for_workflow.py) — Run a two-step content planner and read the workflow session from memory.
