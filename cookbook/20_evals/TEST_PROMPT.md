# Verify evaluations

Read the [setup](README.md) and [style guide](../STYLE_GUIDE.md). Use a clean temporary working directory for SQLite. Only exercise paid providers and published indexes when authorized.

From the repository root, check the structure, list a suite and compare the two offline history runs.

```bash
.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/20_evals --recursive
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py --list
.venvs/demo/bin/python cookbook/20_evals/05_knowledge/history.py
FULL_PAGE=1 .venvs/demo/bin/python cookbook/20_evals/05_knowledge/history.py
```

Confirm the full-page run uses fewer tool calls. Check both successful and invalid tool results in the [scoring example](01_scorers/). For saved evaluations, run twice and check both records. Test local startup and listing separately from executing a suite. Record each path, observed result and remaining gaps in its folder’s test log. Distinguish offline runs, simulated model responses and live provider checks.
