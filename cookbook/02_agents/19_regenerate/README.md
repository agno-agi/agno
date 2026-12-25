# Fork a session

Set `OPENAI_API_KEY` in an activated environment with `agno`, `openai` and `sqlalchemy`. Run from the repository root with sample data. Each script makes three paid model requests and keeps its local data in memory.

## Compare three drafts

[Regenerate](01_regenerate.py) · Expect one `REGENERATED` run and two `COMPLETED` runs with different IDs. The first draft is still stored but drops out of normal conversation history. Set `replace_original=True` on the last call to replace the second draft too. Storage lasts for one invocation.

```bash
python cookbook/02_agents/19_regenerate/01_regenerate.py
```

Use [regeneration](../19_regenerate/) to try another answer in the same session. Use a session fork to give each conversation its own history.
