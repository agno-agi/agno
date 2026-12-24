# Verify Learning examples

Read [setup and prerequisites](README.md) and the [style guide](../STYLE_GUIDE.md). Check each changed script from the repository root.

```bash
.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/15_learning --recursive
.venvs/demo/bin/python cookbook/15_learning/06_variations/02_learning_true_shorthand.py
```

Confirm Charlie sees the preference and Sam has no saved memories. Check imports separately from live runs. Use temporary directories for SQLite and a dedicated disposable database for pgvector. Only run examples that use providers or web search when authorized. Stop the demo server after checking the local learning endpoint.

Record each path, mode, result and skipped dependencies in the folder’s test log. Distinguish local checks, simulated responses and live provider behavior.
