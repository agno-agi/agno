# Session context

Keep the session ID fixed while the agent summarizes a conversation or revises a plan. Compare the stored context before and after a task is completed.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_summary_mode.py](01_summary_mode.py)

Inspect the session summary as you diagnose a bug.

```bash
.venvs/demo/bin/python cookbook/15_learning/03_session_context/01_summary_mode.py
```

### [02_planning_mode.py](02_planning_mode.py)

Update a deployment plan as each task is completed.

```bash
.venvs/demo/bin/python cookbook/15_learning/03_session_context/02_planning_mode.py
```
