# Remember a decision

Give the agent `fs.tools()` and include `fs.instructions()` in its instructions.
[remember_decision.py](remember_decision.py) uses the same SQLite database
each time. Run it twice from the repository root with `agno`, `sqlalchemy` and
`openai` installed and `OPENAI_API_KEY` set. These examples send sample data
to OpenAI and can incur charges.

```bash
python cookbook/13_filesystem/01_getting_started/remember_decision.py
python cookbook/13_filesystem/01_getting_started/remember_decision.py
```

The first run saves the database choice in `notes/decisions.md`. The second
starts a new conversation and reads the file to answer the question. Change
the path `tmp/filesystem/getting_started.db` to start with an empty store.

## Inspect files on disk

[local_backend.py](local_backend.py) gives the agent a fresh directory under
`tmp/` using `LocalFileSystem`. Look for the summary and URL log in the printed tree.

```bash
python cookbook/13_filesystem/01_getting_started/local_backend.py
```

For direct reads and writes without an agent, see the [quickstart](../00_quickstart/).
