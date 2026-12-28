# Approve a group of steps

A single question controls both normalization and counting. No API key is needed.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [steps_pipeline_confirmation.py](steps_pipeline_confirmation.py)

Enter `y` to count three yes votes out of four. Press Enter on another run to skip both steps and still see the report. Add `--stream` to follow events up to the pause and reload the same run for your decision.

```bash
python cookbook/04_workflows/08_human_in_the_loop/steps/steps_pipeline_confirmation.py
```
