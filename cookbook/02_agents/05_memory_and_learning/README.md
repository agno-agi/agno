# Remember user preferences

Keep the user ID fixed and change the session ID. A second conversation can then use a fact saved during the first one. Compare a free-form memory with a field in a user profile.

Run from the repository root in an activated environment with `OPENAI_API_KEY` set. OpenAI receives the fictional details and questions. Answer and memory requests can incur charges. Both scripts use in-memory SQLite, so the data lasts for one run of the script.

## Save a preference

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/02_agents/05_memory_and_learning/memory_manager.py
```

[Memory manager](memory_manager.py) asks the agent to remember a programming language. Look for Python in the saved memory, then in the answer from the next session.

## Save a preferred name

```bash
python cookbook/02_agents/05_memory_and_learning/learning_machine.py
```

[Learning machine](learning_machine.py) asks the agent to save Alex as Alexandra’s preferred name. Compare the printed `preferred_name` field with the badge suggestion from the arrival session. Try another nickname.

Both examples let the model decide when to save a fact. If it skips the write, the script stops before the second conversation. Explore [memory](../../14_memory/) and [learning](../../15_learning/) for more ways to control what the agent retains.
