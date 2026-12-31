# Code Scorer

Score typed outputs with deterministic Python. `CodeScorer` accepts a named
function returning a Boolean, a value from 0 to 1, or a complete `Score`.

## Files

- `check_typed_answer.py` — exact Boolean scoring over one typed field.
- `continuous_score.py` — partial credit for independently verified
  intermediate fields with a strict pass threshold.
- `custom_score.py` — implements the public `Scorer` protocol and returns
  reasons plus structured details.

## When to use

Use code when correctness is executable: arithmetic, schema checks, SQL test
results, or any exact invariant. Boolean scores are the clearest learning-zone
signal because score variation then means exactly `0 < pass_rate < 1`.

See [`02_task_sets/`](../02_task_sets/) for providing expected values. Use
[`04_judge_scorer/`](../04_judge_scorer/) only when quality cannot be reduced
to a deterministic check.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every model call uses `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/03_code_scorer/check_typed_answer.py
python cookbook/22_environments/03_code_scorer/continuous_score.py
python cookbook/22_environments/03_code_scorer/custom_score.py
```
