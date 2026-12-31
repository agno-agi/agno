# Async Rollouts

Run independent attempts concurrently from an async application. The result
shape is the same as the synchronous runner, including the grid, pass rates,
fingerprints, and learning-zone selection.

## Files

- `parallel_attempts.py` — await `arun_rollouts()` with bounded concurrency.
- `async_export.py` — run asynchronously, then export passing middle-band traces.

## When to use

Use async rollouts in services, notebooks with an async entry point, or batch
jobs where model latency dominates. Concurrency changes wall-clock time, not the
meaning or ordering of the recorded attempts.

Calibrate the tasks first with
[`07_difficulty_calibration/`](../07_difficulty_calibration/). Next,
[`09_task_selection/`](../09_task_selection/) runs only a chosen subset.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Export writes a dataset; it does not train a model.

Exports can replace files in `data/generated/` beside these scripts.
Use sample data. If no task has both a pass and a failure, the script
skips the export and leaves previous files unchanged.

```bash
python cookbook/22_environments/08_async_rollouts/parallel_attempts.py
python cookbook/22_environments/08_async_rollouts/async_export.py
```
