# Your First Environment

Run one agent four times on each of three tasks. Each row shows the
outcomes for a task. Look for rows with a mix of passes and failures.

## Files

- `score_attempts.py` — the smallest complete environment: typed output, tasks,
  `CodeScorer`, and a grid of attempts.
- `with_summary.py` — reads the grid through the stable `summary()` mapping.
- `with_fingerprints.py` — inspects the environment and policy fingerprints
  stamped on a run.

## When to use

Compare a short multiplication with a longer calculation. If every attempt
passes, try changing the difficulty or adding a new task.

Continue to [task sets](../02_task_sets/) to add IDs, metadata or a JSONL file.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every model call uses `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/01_first_environment/score_attempts.py
python cookbook/22_environments/01_first_environment/with_summary.py
python cookbook/22_environments/01_first_environment/with_fingerprints.py
```
