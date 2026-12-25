# Fork a team session

[Copy a travel conversation](01_fork_session.py) with two sample forecasts. Ask which city is sunnier only in the branch. Then copy that branch again to see where each answer came from.

Run from the repository root with an activated environment and `OPENAI_API_KEY` set privately. Model calls can incur charges. Copying a session is a database operation. SQLite holds all three sessions in memory until the script exits.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/26_fork_session/01_fork_session.py
```

`team.afork_session()` creates a new session and gives each copied run a fresh ID. `add_history_to_context=True` lets the leader read both inherited forecasts. The leader uses `store=False` so Agno supplies that history.

Look for two team answers in `weekend`, three in the branch and three in the final copy. The final session’s parent is the first branch. The two inherited forecasts still point to `weekend` through `run.forked_from_session_id`. The comparison points to the first branch.

The script prints team runs separately from delegated work. In this version, copied member rows retain the original team run’s `parent_run_id`. Use the session and run lineage fields above to trace the copies.

To explore one alternative answer in the same session, [fork a single run](../25_time_travel/).
