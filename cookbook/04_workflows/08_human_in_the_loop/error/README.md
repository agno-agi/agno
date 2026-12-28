# Retry or skip a failed lookup

The sample inventory check times out once. Both examples use local data and need no API key.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [error_retry_skip.py](error_retry_skip.py)

Type `y` to retry the stock check. The second lookup finds 12 notebooks. On another run, press Enter to get a report without a count.

```bash
python cookbook/04_workflows/08_human_in_the_loop/error/error_retry_skip.py
```

## [error_retry_skip_streaming.py](error_retry_skip_streaming.py)

Watch for `StepError` before the question. Type `y` to see the stock step continue, or press Enter to go straight to the report. Both paths finish with `WorkflowCompleted`.

```bash
python cookbook/04_workflows/08_human_in_the_loop/error/error_retry_skip_streaming.py
```
