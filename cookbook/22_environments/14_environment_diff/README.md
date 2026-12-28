# Environment Diff

Compare pass rates task by task when two results share the same environment
fingerprint. A model-policy change is comparable; a task, scorer, tool, or
prompt change is not.

## Files

- `compare_policies.py` — compare low- and high-reasoning policies on one environment.
- `task_subset.py` — diff a selected task subset without hiding unmatched rows.
- `mismatch_guard.py` — show the exception raised when the environment changed.

## When to use

Use this after [`13_saved_baselines/`](../13_saved_baselines/) to turn a
candidate run into per-task deltas. Use
[`15_prompt_comparison/`](../15_prompt_comparison/) for prompt edits: prompt
changes alter the environment fingerprint and therefore cannot use
`EnvironmentDiff`.

Both comparable policies here are `gpt-6.1-terra`; only the reasoning effort changes.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.


```bash
python cookbook/22_environments/14_environment_diff/compare_policies.py
python cookbook/22_environments/14_environment_diff/task_subset.py
python cookbook/22_environments/14_environment_diff/mismatch_guard.py
```
