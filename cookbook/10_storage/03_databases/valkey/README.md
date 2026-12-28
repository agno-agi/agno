# Valkey

Install `valkey-glide-sync`. Set `STORAGE_VALKEY_HOST` to a local test server and optionally set `STORAGE_VALKEY_PORT` (default 6379). These examples assume a local instance without authentication. Keys use the `cookbook_storage` prefix.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/valkey/valkey_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

## Examples

- [valkey_for_agent.py](valkey_for_agent.py) — Recall a travel plan across two calls and read its session from Valkey.
- [valkey_for_team.py](valkey_for_team.py) — Save a structured team briefing in Valkey and read the session back.
- [valkey_for_workflow.py](valkey_for_workflow.py) — Run a two-step content planner and read the workflow session from Valkey.
