# Resume after a deadline

Agno checks the deadline when the paused workflow resumes. No background timer makes the decision. These examples need no API key or input.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [hitl_timeout.py](hitl_timeout.py)

Wait six seconds. The five-second deadline has passed, so the workflow approves a lunch invitation and prints a local preview.

```bash
python cookbook/04_workflows/08_human_in_the_loop/timeout/hitl_timeout.py
```

## [confirmation_timeout.py](confirmation_timeout.py)

The badge step asks for confirmation before it runs. After three seconds, the workflow resumes past its two-second deadline. The step is skipped and registration finishes without badges.

```bash
python cookbook/04_workflows/08_human_in_the_loop/timeout/confirmation_timeout.py
```
