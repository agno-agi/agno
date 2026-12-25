# Run steps in order

Turn a list of commits into release notes. The reviewer selects changes that affect users. The writer receives that selection as input.

From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/sequence_of_steps.py
```

Both steps should include CSV export and the search fix. The test fixture change should disappear in the first step. Try adding a change that users will notice.

## Add Python functions

[sequence_with_functions.py](sequence_with_functions.py)

Follow the public changes through a Python filter, an agent and a formatter. Only the public lines reach the writer. Use `--stream` to inspect step boundaries or `--async` for asynchronous execution. Combine both flags to follow the asynchronous event stream. This example makes a paid model call.

```bash
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/sequence_with_functions.py --async --stream
```

## Group steps without a model

```bash
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/workflow_using_steps.py
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/workflow_using_steps_nested.py
```

[workflow_using_steps.py](workflow_using_steps.py)

The `Steps` group splits a task list, removes duplicates in order and adds checkboxes. Look for three tasks with only one review. Try `--async` to run the group asynchronously.

[workflow_using_steps_nested.py](workflow_using_steps_nested.py)

Two conditions inside `Parallel` check the input independently. The checklist reads nested outputs by name. Compare the guide and example together, the guide alone and an internal refactor. The checklist always includes the release notes.

See also [executor events](../../06_advanced_concepts/run_control/executor_events.py), [file input](workflow_with_file_input.py) and [session metrics](workflow_with_session_metrics.py).

## Combine a team, a function and an agent

From the Agno repository root, activate the demo environment and set `OPENAI_API_KEY`. OpenAI requests can incur charges.

A review team identifies customer-facing changes, a Python function formats its findings and a writer turns the result into a release announcement.

```bash
python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/mixed_execution.py
```

## Inspect workflow session metrics

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges.

[workflow_with_session_metrics.py](workflow_with_session_metrics.py) · Review and Write use a team and an agent. Compare their token counts and timings with the workflow duration and the session tokens. The session aggregates step metrics. Check delegated member runs separately when estimating total usage.

```bash
python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/workflow_with_session_metrics.py
```

## Summarize an attached CSV

[workflow_with_file_input.py](./workflow_with_file_input.py) creates an in-memory CSV with one donation per library branch. The first step reads the attachment from `step_input.files`. The next step totals the parsed rows from `previous_step_content`. No download, model key or external database is needed.

```bash
uv pip install -U agno
python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/workflow_with_file_input.py
```

Look for 24 books across three branches. Add another row for North to change the total while keeping the same branch count.
