# Confirm a custom function

The two decorated functions run locally. Each uses temporary SQLite and requires no model key. Approval runs the function and a refusal skips it. Compare the [step configuration](./01_basic_step_confirmation.py) with the `@pause` decorator.

Run either script from the repository root in an active Python environment.

```bash
uv pip install -U "agno[sqlite]"
```

## [Confirm a custom workflow function](./02_custom_function_step_confirmation.py)

Enter `y` to turn the library notes into a Friday announcement. Press Enter on a second run to skip the decorated function and keep the notes.

```bash
python cookbook/04_workflows/08_human_in_the_loop/confirmation/02_custom_function_step_confirmation.py
```

## [Resume an async workflow step](./04_async_step_confirmation.py)

Enter `y` to count five words. Press Enter to skip the async function. The workflow resumes with `acontinue_run` in either case.

```bash
python cookbook/04_workflows/08_human_in_the_loop/confirmation/04_async_step_confirmation.py
```

## [Review a step while streaming](03_step_confirmation_streaming.py)

The draft appears before the review prompt. Enter `y` to include the compass reminder or press Enter to skip it. Look for the preview either way. The script reloads the paused run by ID from in-memory SQLite and resumes its event stream.

```bash
python cookbook/04_workflows/08_human_in_the_loop/confirmation/03_step_confirmation_streaming.py
```

## Resume a reviewed greeting

Set `OPENAI_API_KEY` in your environment. Model calls may incur charges. Each example keeps the run in temporary SQLite storage only until the script exits.

Run from the repository root in an active Python environment.

```bash
uv pip install -U "agno[sqlite]" openai
python cookbook/04_workflows/08_human_in_the_loop/confirmation/04_step_continued_event.py
```

- [04_step_continued_event.py](./04_step_continued_event.py) Approve a greeting step and watch the stream report StepContinued. Type `y` to see `StepContinued` before the greeting or press Enter to cancel before the model runs.
