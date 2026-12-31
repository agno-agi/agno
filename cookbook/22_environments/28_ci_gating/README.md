# CI Gating

Turn environment evidence into an explicit release decision. CI should parse
stable result data, print the reason for a decision, and leave the presentation
grid available for humans.

## Files

- `check_pass_rate.py` — gate on aggregate pass rate and unscored attempts from `summary()`.
- `per_task_floor.py` — require every task to meet an individual reliability floor.
- `baseline_regression.py` — reject task-level drops beyond a configured tolerance.

## When to use

Use CI gates after local calibration has produced meaningful task rows. An
aggregate gate is compact but can hide one weak task; a per-task floor protects
critical cases; a baseline diff catches regressions without requiring perfection.
The baseline example compares `gpt-6.1-terra` high reasoning with a low-reasoning
candidate through a policy-only model override.

The dataset workflow in
[`27_verified_dataset/`](../27_verified_dataset/) uses the same pass-rate
evidence for curation. Saved results and diffs are introduced in
[`13_saved_baselines/`](../13_saved_baselines/) and
[`14_environment_diff/`](../14_environment_diff/).

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
The baseline example replaces `data/generated/ci_baseline.json` in this folder.
Use sample data, as the file can include full transcripts.

The normal teaching commands exit successfully so
their live runs can be inspected. Every file accepts `--enforce`, which maps a
FAIL decision to exit status 1 for production CI. The configurable thresholds
are `--minimum-pass-rate`, `--minimum-task-rate`, and `--maximum-drop`.

```bash
python cookbook/22_environments/28_ci_gating/check_pass_rate.py
python cookbook/22_environments/28_ci_gating/per_task_floor.py
python cookbook/22_environments/28_ci_gating/baseline_regression.py

# Production enforcement examples: FAIL exits with status 1.
python cookbook/22_environments/28_ci_gating/check_pass_rate.py --enforce
python cookbook/22_environments/28_ci_gating/per_task_floor.py --enforce --minimum-task-rate 1.0
python cookbook/22_environments/28_ci_gating/baseline_regression.py --enforce --maximum-drop 0.0
```
