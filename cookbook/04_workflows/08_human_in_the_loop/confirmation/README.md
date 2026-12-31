# Confirm a step before it runs

[Compare open tickets](basic_step_confirmation.py). Type `y` to see the change from 40 to 30 tickets. Press Enter on a second run to skip the comparison. The report runs in either case.

Run from the repository root in an activated environment. These first two examples need no model key.

```bash
uv pip install -e libs/agno sqlalchemy
python cookbook/04_workflows/08_human_in_the_loop/confirmation/basic_step_confirmation.py
python cookbook/04_workflows/08_human_in_the_loop/confirmation/step_confirmation_streaming.py
```

[Stream the reminder](step_confirmation_streaming.py) to see the pause and the saved run. Type `y` to append “Bring a compass.” or press Enter to keep only the workshop time.

The next two examples use the `@pause` decorator on a Python function. Both run locally.

## [Confirm a custom workflow function](./custom_function_step_confirmation.py)

Enter `y` to turn the library notes into a Friday announcement. Press Enter on a second run to skip the decorated function and keep the notes.

```bash
python cookbook/04_workflows/08_human_in_the_loop/confirmation/custom_function_step_confirmation.py
```

## [Resume an async workflow step](./async_step_confirmation.py)

Enter `y` to count five words. Press Enter to skip the async function. The workflow resumes with `acontinue_run` in either case.

```bash
python cookbook/04_workflows/08_human_in_the_loop/confirmation/async_step_confirmation.py
```

## [Review a step while streaming](step_confirmation_streaming.py)

The draft appears before the review prompt. Enter `y` to include the compass reminder or press Enter to skip it. Look for the preview either way. The script reloads the paused run by ID from in-memory SQLite and resumes its event stream.

```bash
python cookbook/04_workflows/08_human_in_the_loop/confirmation/step_confirmation_streaming.py
```

## Resume a reviewed greeting

Set `OPENAI_API_KEY` in your environment. Model calls may incur charges. Each example keeps the run in temporary SQLite storage only until the script exits.

Run from the repository root in an active Python environment.

```bash
uv pip install -U "agno[sqlite]" openai
python cookbook/04_workflows/08_human_in_the_loop/confirmation/step_continued_event.py
```

- [step_continued_event.py](./step_continued_event.py) Approve a greeting step and watch the stream report StepContinued. Type `y` to see `StepContinued` before the greeting or press Enter to cancel before the model runs.
