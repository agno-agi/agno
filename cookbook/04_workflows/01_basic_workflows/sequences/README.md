# Combine workflow steps

Try [three release checks](workflow_using_steps_nested.py) with Agno installed. Run from the repository root in an activated environment. This example needs no API key.

```bash
python cookbook/04_workflows/01_basic_workflows/sequences/workflow_using_steps_nested.py
```

Two conditions inside `Parallel` check the input independently. The checklist reads nested outputs by name. Compare the guide and example together, the guide alone and an internal refactor. The checklist always includes the release notes.

Start with the [release checklist](../../00_quickstart/release_checklist.py) for a simpler group. See [executor events](../../06_advanced_concepts/run_control/executor_events.py) to follow a run in more detail.

## Combine a team, a function and an agent

From the Agno repository root, activate the demo environment and set `OPENAI_API_KEY`. OpenAI requests can incur charges.

[A review team](mixed_execution.py) identifies customer-facing changes, a Python function formats its findings and a writer turns the result into a release announcement.

```bash
python cookbook/04_workflows/01_basic_workflows/sequences/mixed_execution.py
```

## Inspect workflow session metrics

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges.

[workflow_with_session_metrics.py](workflow_with_session_metrics.py) · Review and Write use a team and an agent. Compare their token counts and timings with the workflow duration and the session tokens. The session aggregates step metrics. Check delegated member runs separately when estimating total usage.

```bash
python cookbook/04_workflows/01_basic_workflows/sequences/workflow_with_session_metrics.py
```

## Summarize an attached CSV

[workflow_with_file_input.py](./workflow_with_file_input.py) creates an in-memory CSV with one donation per library branch. The first step reads the attachment from `step_input.files`. The next step totals the parsed rows from `previous_step_content`. No download, model key or external database is needed.

```bash
python cookbook/04_workflows/01_basic_workflows/sequences/workflow_with_file_input.py
```

Look for 24 books across three branches. Add another row for North to change the total while keeping the same branch count.
