# User profiles

Check the stored profile after each turn. Try changing a preferred name. In the third example, compare the custom developer fields with the built-in name fields.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_always_extraction.py](01_always_extraction.py)

Watch a structured profile evolve across conversations.

```bash
.venvs/demo/bin/python cookbook/15_learning/02_user_profile/01_always_extraction.py
```

### [02_agentic_mode.py](02_agentic_mode.py)

Ask the agent to save a name, recall it and update it.

```bash
.venvs/demo/bin/python cookbook/15_learning/02_user_profile/02_agentic_mode.py
```

### [03_custom_schema.py](03_custom_schema.py)

Extend a profile with a developer’s role and programming preferences. Check the saved profile after each turn. The role and programming stack can arrive in separate sessions. Validate strings before interpreting them as numbers or lists.

```bash
.venvs/demo/bin/python cookbook/15_learning/02_user_profile/03_custom_schema.py
```
