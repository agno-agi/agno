# Difficulty Calibration

Tune task difficulty until repeated attempts expose the model's boundary. Add
steps, larger operands, or controlled ambiguity gradually; do not accept an
all-full grid as evidence that a benchmark is useful.

## Files

- `difficulty_ladder.py` — build an easy-to-edge difficulty ladder.
- `chained_arithmetic.py` — add independently checkable arithmetic stages.
- `ambiguity_ladder.py` — increase uncertainty through natural-language scope.

## When to use

Use calibration before publishing a benchmark or exporting its passing traces.
Anchors confirm basic competence, while the middle band shows where attempts
still disagree. Tasks with zero passes may need decomposition instead of more
samples.

This operationalizes the learning-zone selection in
[`06_learning_zone/`](../06_learning_zone/). Once the task set has a useful
spread, [`08_async_rollouts/`](../08_async_rollouts/) runs it concurrently.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Calibrate against observed grids, not task labels
such as "easy" or "hard".

```bash
python cookbook/22_environments/07_difficulty_calibration/difficulty_ladder.py
python cookbook/22_environments/07_difficulty_calibration/chained_arithmetic.py
python cookbook/22_environments/07_difficulty_calibration/ambiguity_ladder.py
```
