# Team memory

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

## Inspect context in a new session

Run from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Model requests can incur charges, including member calls. Use fictional data. Both scripts below remove their temporary SQLite files on exit.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/06_memory/03_memories_in_context.py
python cookbook/03_teams/06_memory/learning_machine.py
```

[Include Saved Memories in Team Context](03_memories_in_context.py) · `update_memory_on_run` starts memory extraction in the background. The leader can receive saved observations on later runs with `add_memories_to_context`. The same user ID connects these two sessions. Members have independent memory settings.

[Let a Team Save a Profile and Preference](learning_machine.py) · The default profile holds name fields. A separate user memory store can save a writing preference. Both use `AGENTIC` mode, so a write depends on the leader choosing a tool. Compare the recorded tool names and stored values with the next session's answer. Change the writing preference and inspect the second answer.
