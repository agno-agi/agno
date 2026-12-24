# memory

Examples for team workflows in memory.

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Files

- 01_team_with_memory_manager.py - Demonstrates team with memory manager.
- 02_team_with_agentic_memory.py - Demonstrates team with agentic memory.
- 03_memories_in_context.py - Demonstrates add_memories_to_context.
- learning_machine.py - Demonstrates learning machine.

## Compare two ways to save a preference

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Any session data here lasts only for the current process. These two examples use an in-memory database.

```bash
uv pip install -e libs/agno openai
```

[02_team_with_agentic_memory.py](02_team_with_agentic_memory.py) · Let a team decide when to save a preference and recall it in a new session. Check the saved hobby before reading the suggestion in a fresh session. Use a different user ID for the second request and compare.

```bash
python cookbook/03_teams/06_memory/02_team_with_agentic_memory.py
```

[01_team_with_memory_manager.py](01_team_with_memory_manager.py) · Use a memory manager to extract preferences automatically after team runs. Inspect the stored preference after the introduction. The Saturday request uses another session for the same user. Try a different hobby.

```bash
python cookbook/03_teams/06_memory/01_team_with_memory_manager.py
```
