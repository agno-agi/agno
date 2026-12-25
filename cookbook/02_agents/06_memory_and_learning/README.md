# 06_memory_and_learning

Examples for persistent memory and learning behavior.

## Files
- `learning_machine.py` - Demonstrates LearningMachine-based learning.
- `memory_manager.py` - Save a preference and retrieve it in another session for the same user.

## Try the memory manager

Set `OPENAI_API_KEY` privately in an activated environment. From the repository root, run the following commands.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/02_agents/06_memory_and_learning/memory_manager.py
```

[The memory manager](memory_manager.py) uses an in-memory SQLite database. Look for a saved preference, then a reply from a different session. The agent decides when to call its memory tool. The database closes at the end of the script. OpenAI receives the sample preference and questions. Answer and memory requests can incur charges.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/06_memory_and_learning/<file>.py`
