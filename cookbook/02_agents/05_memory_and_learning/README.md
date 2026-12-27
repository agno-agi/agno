# Remember user preferences

Examples for persistent memory and learning behavior.

## Files
- `learning_machine.py` - Demonstrates LearningMachine-based learning.
- `memory_manager.py` - Save a preference and retrieve it in another session for the same user.

## Try the memory manager

Set `OPENAI_API_KEY` privately in an activated environment. From the repository root, run the following commands.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/02_agents/05_memory_and_learning/memory_manager.py
```

[The memory manager](memory_manager.py) uses an in-memory SQLite database. Look for a saved preference, then a reply from a different session. The agent decides when to call its memory tool. The database closes at the end of the script. OpenAI receives the sample preference and questions. Answer and memory requests can incur charges.

## Recall a name across sessions

[Learning Machine](learning_machine.py) · Look for Alex in the saved profile, then check the reply in a fresh session for the same user. Try another nickname. The agent decides whether to call the profile tool. The in-memory SQLite database is discarded on exit.

```bash
python cookbook/02_agents/05_memory_and_learning/learning_machine.py
```
