# Choose the next step

Both examples use local functions and need no model key.

Run from the repository root in an activated environment with Agno and SQLAlchemy installed. Each run uses temporary SQLite storage.

## [condition_user_decision.py](condition_user_decision.py)

Type `y` to group four tickets by topic. Press Enter for the total. Run again with `--reject skip` to skip both calculations or `--reject cancel` to stop before the report. Use `--no-else` to leave out the fallback step.

```bash
python cookbook/04_workflows/08_human_in_the_loop/condition/condition_user_decision.py
```

## [condition_on_error.py](condition_on_error.py)

The first seat lookup deliberately times out. Type `y` to retry and find eight seats or press Enter to finish without a count. With `--on-error skip`, the failed lookup stays in the result and the report still runs. With `--on-error fail`, expect a timeout error and a nonzero exit.

```bash
python cookbook/04_workflows/08_human_in_the_loop/condition/condition_on_error.py
```
