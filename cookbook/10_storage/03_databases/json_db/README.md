# JSON file storage

The example writes JSON files under `tmp/storage/json/`. Use a fresh directory when experimenting with the file format.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/json_db/json_for_workflows.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

## Examples

- [json_for_agent.py](json_for_agent.py) — Recall a travel plan across two calls and read its session from JSON files.
- [json_for_team.py](json_for_team.py) — Save a structured team briefing in JSON files and read the session back.
- [json_for_workflows.py](json_for_workflows.py) — Run a two-step content planner and read the workflow session from JSON files.
