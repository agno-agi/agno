# Learning Zone

Find tasks whose repeated attempts include both passes and failures. For a
binary scorer, the learning zone is exactly `0 < pass_rate < 1`: neither already
mastered nor consistently failed.

## Files

- `find_mixed_results.py` — run a mixed task set and call `learning_zone()`.
- `select_middle_band.py` — make the strict partial-pass-rate filter explicit.
- `saturated_tasks.py` — contrast saturated tasks with useful middle-band tasks.

## When to use

Use the learning zone to decide where more examples, prompt work, or verified
dataset curation can add signal. Full-pass tasks add repetition but little new
information; zero-pass tasks may be beyond the current policy.

This builds on the scorers in [`03_code_scorer/`](../03_code_scorer/),
[`04_judge_scorer/`](../04_judge_scorer/), and
[`05_tool_call_scorer/`](../05_tool_call_scorer/). Next,
[`07_difficulty_calibration/`](../07_difficulty_calibration/) shows how to
move a task into this band.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
This is repeated verification and task selection,
not a live RL reward loop.

```bash
python cookbook/22_environments/06_learning_zone/find_mixed_results.py
python cookbook/22_environments/06_learning_zone/select_middle_band.py
python cookbook/22_environments/06_learning_zone/saturated_tasks.py
```
