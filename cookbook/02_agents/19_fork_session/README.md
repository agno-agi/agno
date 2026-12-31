# Fork a session

Set `OPENAI_API_KEY` in an activated environment with `agno`, `openai` and `sqlalchemy`. Run from the repository root with sample data. The script makes three paid model requests and keeps its local data in memory.

## Explore two itineraries

[Fork a Session](fork_session.py) · The two sessions share the morning plan but have distinct run IDs. Only the branch has a parent. Change the branch destination and check the original itinerary. `store=False` makes the model receive the history from the local in-memory SQLite database.

```bash
python cookbook/02_agents/19_fork_session/fork_session.py
```

Use [regeneration](../17_regenerate/) to try another answer in the same session. Use a session fork to give each conversation its own history.
