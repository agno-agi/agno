# Custom learning stores

The first store follows keywords in messages. Compare its in-memory state with the project notes the second example writes using agent tools and reloads from SQLite.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_minimal_custom_store.py](01_minimal_custom_store.py)

Add an in-memory project store that identifies goals and blockers by keyword.

```bash
.venvs/demo/bin/python cookbook/15_learning/08_custom_stores/01_minimal_custom_store.py
```

### [02_custom_store_with_db.py](02_custom_store_with_db.py)

Use agent tools to save structured project notes and reload them from SQLite.

```bash
.venvs/demo/bin/python cookbook/15_learning/08_custom_stores/02_custom_store_with_db.py
```
