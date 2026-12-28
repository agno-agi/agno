# Store memories in SurrealDB

Start with [two sample records](standalone_memory_surreal.py). All five examples use an embedded database by default. The [connection helper](_store.py) closes it after each run. No separate server is needed.

Run these commands from the repository root in an activated environment.

```bash
uv pip install agno surrealdb==2.0.0
python cookbook/92_integrations/surrealdb/standalone_memory_surreal.py
python cookbook/92_integrations/surrealdb/memory_search_surreal.py
```

The first example deletes the hobby and replaces Jane’s name. Only Jane Mary Doe should remain. The [search example](memory_search_surreal.py) reads the oldest and newest memory. Expect hiking first and reading last. Both commands work without credentials or model calls.

## Try model-assisted memory

Install `openai` and set `OPENAI_API_KEY`. Model calls can incur charges. Use only sample data you can share with the provider.

| Example | What to check |
| --- | --- |
| [Search by meaning](memory_search_surreal.py) | Add `--agentic` to the search command. The weekend question should retrieve hiking even though reading was saved more recently. |
| [Create memories](memory_creation.py) | John’s photography note is stored directly. Jane’s chess preference comes from the conversation. Check that their records stay separate. |
| [Control memory tools](db_tools_control.py) | Ask an agent to remember two hobbies and replace photography with rock climbing. Compare the recalled hobbies with the final records. |
| [Customize extraction](custom_memory_instructions.py) | Compare the same note under two policies. Only the academic policy should exclude chess and postcards. Add `--claude` to use Claude Sonnet 4.6 for the general policy. This also needs `anthropic` and `ANTHROPIC_API_KEY`. |

```bash
python cookbook/92_integrations/surrealdb/memory_search_surreal.py --agentic
python cookbook/92_integrations/surrealdb/memory_creation.py
python cookbook/92_integrations/surrealdb/db_tools_control.py
python cookbook/92_integrations/surrealdb/custom_memory_instructions.py
```

## Try a local server

To inspect the records after Python exits, start a disposable SurrealDB instance in another terminal. Only use these example credentials on loopback. Make sure port 8000 is free.

```bash
docker run --rm -p 127.0.0.1:8000:8000 surrealdb/surrealdb:latest start --user root --pass root memory
```

Run the creation example with `--server`. This writes to the `memories` database in the `agno` namespace. Repeated runs can add records. Stop the container with Ctrl+C to discard the data.

```bash
python cookbook/92_integrations/surrealdb/memory_creation.py --server
```
