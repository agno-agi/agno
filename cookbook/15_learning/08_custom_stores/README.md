# Custom learning stores

The first store follows keywords in messages. Compare its in-memory state with the project notes the second example writes using agent tools and reloads from SQLite.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [project_context.py](project_context.py)

Add an in-memory project store that identifies goals and blockers by keyword.

```bash
.venvs/demo/bin/python cookbook/15_learning/08_custom_stores/project_context.py
```

### [project_notes.py](project_notes.py)

Use agent tools to save structured project notes and reload them from SQLite.

```bash
.venvs/demo/bin/python cookbook/15_learning/08_custom_stores/project_notes.py
```
