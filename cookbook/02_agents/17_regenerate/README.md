# Regenerate a response

Set `OPENAI_API_KEY` in an activated environment with `agno`, `openai` and `sqlalchemy`. Run from the repository root with sample data. The script makes three paid model requests and keeps its local data in memory.

## Compare three drafts

[Regenerate](regenerate.py) · Expect one `REGENERATED` run and two `COMPLETED` runs with different IDs. The first draft is still stored but drops out of normal conversation history. Set `replace_original=True` on the last call to replace the second draft too. Storage lasts for one invocation.

```bash
python cookbook/02_agents/17_regenerate/regenerate.py
```

To give each conversation its own history, [fork the session](../19_fork_session/).
