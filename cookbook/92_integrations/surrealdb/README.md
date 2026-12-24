# Store memories in SurrealDB

## Setup

Use the [demo environment](../../../scripts/demo_setup.sh), Docker and a
disposable database. These scripts connect to `ws://localhost:8000` with local
test credentials and write sample users in the `agno` namespace and `memories`
database. Repeated runs can add records. Never point them at shared user data.

Install the Python client from the repository root. Start the test server in a
separate terminal. Bind it to loopback so the sample credentials stay local.

```bash
uv pip install --python .venvs/demo/bin/python 'surrealdb>=1.0.4,<3'
docker run --rm -p 127.0.0.1:8000:8000 surrealdb/surrealdb:latest start --user root --pass root memory
```

## Try a manual update

[standalone_memory_surreal.py](standalone_memory_surreal.py) uses no model.
It adds two memories for Jane, deletes the hobby and replaces the name.

```bash
.venvs/demo/bin/python cookbook/92_integrations/surrealdb/standalone_memory_surreal.py
```

Look for Jane Mary Doe in the last result. Change the replacement name and
try again with a fresh database. Stop the in-memory server with Ctrl+C to
discard its data.

## Try model-assisted memory

Set `OPENAI_API_KEY` for these examples. Model calls can incur charges.

- [Create memories](memory_creation.py) from text and a conversation.
- [Search memories](memory_search_surreal.py) by recency and with an agent.
- [Give an agent memory tools](db_tools_control.py) and change a user's hobby.
- [Customize extraction](custom_memory_instructions.py) to focus on academic
  interests. The comparison uses Claude Sonnet 4.6 and also needs `anthropic` and
  `ANTHROPIC_API_KEY`.
