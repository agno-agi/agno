# Control individual memories

Use the [demo environment](../../../scripts/demo_setup.sh) from the repository root. Each example creates a fresh SQLite database in memory. The records disappear when the script exits.

```bash
.venvs/demo/bin/python cookbook/14_memory/memory_manager/01_standalone_memory.py
.venvs/demo/bin/python cookbook/14_memory/memory_manager/04_memory_search.py
```

- [Edit individual records](01_standalone_memory.py) prints Jane's name and hobby, then replaces the name and removes only the hobby created during this run.
- [Search by time](04_memory_search.py) prints hiking first and reading last. Swap the two timestamps to reverse the result.

## Model-assisted examples

Set `OPENAI_API_KEY` before running these examples, or before adding `--agentic` to the search command to retrieve by meaning. They send sample data to OpenAI and can incur charges.

- [Create memories](02_memory_creation.py) compares a directly stored fact with facts inferred from messages.
- [Customize capture](03_custom_memory_instructions.py) gives the same input to two managers using separate profiles. Compare which details survive the academic-only instructions.
- [Control database tools](05_db_tools_control.py) allows additions and updates and disables deletion and clearing. Set `update_memories=False` and compare the saved entries.

See [SurrealDB memory examples](../../92_integrations/surrealdb/README.md) for a different storage backend.
