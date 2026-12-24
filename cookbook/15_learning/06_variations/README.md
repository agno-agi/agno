# Learning variations

Run the second script first for an offline example. Charlie sees a stored preference and Sam has no memories. The first and third scripts need `OPENAI_API_KEY`. The third intentionally warns that the database is missing. The fourth uses `ANTHROPIC_API_KEY` and Claude.

From the repository root, follow the [setup guide](../README.md#setup). Pick a script to run.

### [01_async_user_profile.py](01_async_user_profile.py)

Await a profile update before starting a second asynchronous conversation.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/01_async_user_profile.py
```

### [02_learning_true_shorthand.py](02_learning_true_shorthand.py)

Use the memory store created by learning=True without making a model request.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/02_learning_true_shorthand.py
```

### [03_no_db_graceful.py](03_no_db_graceful.py)

See what a second session knows when the agent has no database.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/03_no_db_graceful.py
```

### [04_claude_model.py](04_claude_model.py)

Use Claude for both the conversation and automatic profile extraction.

```bash
.venvs/demo/bin/python cookbook/15_learning/06_variations/04_claude_model.py
```
