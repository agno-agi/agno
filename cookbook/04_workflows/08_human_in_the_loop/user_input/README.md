# Collect input while a workflow is paused

All three examples use temporary SQLite storage. Run from the repository root in an active environment.

```bash
uv pip install -U "agno[sqlite]" openai
```

The score filter and the local brief in the second example run without a key. Set `OPENAI_API_KEY` for the writing agent. Model requests include your preferences and can incur charges.

## [Collect typed settings with @pause](./01_basic_user_input.py)

Try `0.8`, `fast` and `3`. Rounding selects two of three scores. Repeat with `accurate` to select only one. Leave the batch size blank to include all four scores.

```bash
python cookbook/04_workflows/08_human_in_the_loop/user_input/01_basic_user_input.py
```

## [Collect preferences on a workflow step](./02_step_user_input.py)

Enter `casual`, `short` and `y` to request a short draft with examples. Append `--local` to print the same preferences from a Python function without a model request.

```bash
python cookbook/04_workflows/08_human_in_the_loop/user_input/02_step_user_input.py
```

## [Stream a workflow that asks for preferences](./03_step_user_input_streaming.py)

Try `formal`, `short` and `y`. Watch for `StepPaused` before entering preferences and `StepContinued` when generation starts. A blank tone exits before generation.

```bash
python cookbook/04_workflows/08_human_in_the_loop/user_input/03_step_user_input_streaming.py
```
