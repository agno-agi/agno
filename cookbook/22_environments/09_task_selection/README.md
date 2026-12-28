# Task Selection

Run a deliberate subset of an environment without changing its task identity.
Selection is useful for held-out splits, expensive domains, and targeted reruns
after the first pass-rate grid identifies weak rows.

## Files

- `select_tasks.py` — select tasks by metadata and pass them to the runner.
- `rerun_failures.py` — rerun every row that was not saturated at a full pass rate.

## When to use

Use task selection when the complete environment is larger than the question
you need to answer. Always select the original `Task` objects from `env.tasks`;
new lookalike tasks are rejected because they are not part of that environment.

This follows async execution in
[`08_async_rollouts/`](../08_async_rollouts/). The selected passing attempts
become a dataset in [`10_export_sft/`](../10_export_sft/).

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Selection and reruns verify behavior; they do not
update the agent during execution.

```bash
python cookbook/22_environments/09_task_selection/select_tasks.py
python cookbook/22_environments/09_task_selection/rerun_failures.py
```
