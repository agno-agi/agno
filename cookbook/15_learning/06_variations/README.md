# Learning variations

Use `OPENAI_API_KEY` for the async and missing database examples. The latter
intentionally logs a warning. The Claude example uses `ANTHROPIC_API_KEY`.
For an offline comparison, [inspect two users' contexts](../00_quickstart/compare_users.py).

From the repository root, follow the [setup guide](../README.md#setup). Pick a script to run.

### [async_user_profile.py](async_user_profile.py)

Await a profile update before starting a second asynchronous conversation.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/async_user_profile.py
```

### [without_a_database.py](without_a_database.py)

See what a second session knows when the agent has no database.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/without_a_database.py
```

### [claude_model.py](claude_model.py)

Use Claude for both the conversation and automatic profile extraction.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/claude_model.py
```
