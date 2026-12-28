# Session context

Keep the session ID fixed while the agent summarizes a conversation or revises a plan. Compare the stored context before and after a task is completed.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [summarize_discussion.py](summarize_discussion.py)

Inspect the session summary as you diagnose a bug.

```bash
.venvs/demo/bin/python cookbook/15_learning/03_session_context/summarize_discussion.py
```

### [track_progress.py](track_progress.py)

Update a deployment plan as each task is completed.

```bash
.venvs/demo/bin/python cookbook/15_learning/03_session_context/track_progress.py
```
