# Control individual memories

Use the [demo environment](../../../scripts/demo_setup.sh) from the repository root. Each example creates a fresh SQLite database in memory. The records disappear when the script exits.

```bash
python cookbook/14_memory/03_memory_manager/search_memories.py
```

[Search by time](search_memories.py) prints hiking first and reading last. Swap the two timestamps to reverse the result.

See [the quickstart](../00_quickstart/) to edit a single record by ID.

## Model-assisted examples

Set `OPENAI_API_KEY` before running these examples, or before adding `--agentic` to the search command to retrieve by meaning. They send sample data to OpenAI and can incur charges.

- [Create memories](extract_facts.py) compares a directly stored fact with facts inferred from messages.
- [Customize capture](academic_interests.py) gives the same input to two managers using separate profiles. Compare which details survive the academic-only instructions.
- [Control database tools](limit_memory_tools.py) allows additions and updates and disables deletion and clearing. Set `update_memories=False` and compare the saved entries.

```bash
python cookbook/14_memory/03_memory_manager/search_memories.py --agentic
python cookbook/14_memory/03_memory_manager/extract_facts.py
python cookbook/14_memory/03_memory_manager/academic_interests.py
python cookbook/14_memory/03_memory_manager/limit_memory_tools.py
```

See [SurrealDB memory examples](../../92_integrations/surrealdb/README.md) for a different storage backend.
