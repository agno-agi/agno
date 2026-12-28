# Task Sets

Collect repeatable inputs, expected values, ids, and metadata into the task
set an environment verifies. Task ids label the grid and align later diffs.

## Files

- `define_tasks.py` — declares a small tuple of tasks with stable ids.
- `from_jsonl.py` — loads the same shape from checked-in JSONL.
- `with_metadata.py` — selects calibration rows by task metadata.
- `data/chained_arithmetic.jsonl` — local, reviewable task fixture.

## When to use

Use inline `Task` objects for a compact example and JSONL when a task set is
owned and reviewed as data. Metadata is useful for splits and difficulty
slices; it is not added to the prompt automatically.

Start with [`01_first_environment/`](../01_first_environment/) for the
minimal runner. Continue to [`03_code_scorer/`](../03_code_scorer/) to choose
how those task expectations become scores.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every model call uses `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/02_task_sets/define_tasks.py
python cookbook/22_environments/02_task_sets/from_jsonl.py
python cookbook/22_environments/02_task_sets/with_metadata.py
```
