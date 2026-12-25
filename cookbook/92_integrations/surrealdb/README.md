# Store memories in SurrealDB

## Try a manual update

[Edit two sample memories](standalone_memory_surreal.py) with an embedded SurrealDB database. Run from the repository root. This example needs no server, model or credentials.

```bash
uv pip install agno surrealdb==2.0.0
python cookbook/92_integrations/surrealdb/standalone_memory_surreal.py
```

The first line shows a name and hobby. After deleting the hobby and replacing the name, only Jane Mary Doe remains. Try a different replacement name. Each run starts with an empty in-memory database and discards it on exit.

## Setup for the other examples

Use the [demo environment](../../../scripts/demo_setup.sh), Docker and a
disposable database. The remaining scripts connect to `ws://localhost:8000` with local
test credentials and write sample users in the `agno` namespace and `memories`
database. Repeated runs can add records. Never point them at shared user data.

Install the Python client from the repository root. Start the test server in a
separate terminal. Bind it to loopback so the sample credentials stay local.

```bash
uv pip install --python .venvs/demo/bin/python 'surrealdb>=1.0.4,<3'
docker run --rm -p 127.0.0.1:8000:8000 surrealdb/surrealdb:latest start --user root --pass root memory
```

## Try model-assisted memory

Set `OPENAI_API_KEY` for these examples. Model calls can incur charges.

- [Create memories](memory_creation.py) from text and a conversation.
- [Search memories](memory_search_surreal.py) by recency and with an agent.
- [Give an agent memory tools](db_tools_control.py) and change a user's hobby.
- [Customize extraction](custom_memory_instructions.py) to focus on academic
  interests. The comparison uses Claude Sonnet 4.6 and also needs `anthropic` and
  `ANTHROPIC_API_KEY`.
