# Code Fixes

Verify repair decisions against constrained, reviewable choices. These examples
score patch and regression-test ids instead of executing model-written code.

## Files

- `choose_patch.py` — chooses the smallest safe fix for subtle production bugs.
- `patch_selection.py` — distinguishes patches whose hidden concurrency or
  protocol behavior differs.
- `regression_tests.py` — selects the minimal tests needed to lock in a fix.

## When to use

Use this pattern when a task can be expressed as a bounded repair decision and
checked deterministically. Keep untrusted generated code out of the cookbook
process; execute code only inside a separately designed sandbox.

This follows the SQL verification examples in
[`22_sql_generation/`](../22_sql_generation/). Continue to
[`24_structured_extraction/`](../24_structured_extraction/) for typed evidence
reconciliation.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every model call uses `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/23_code_fixes/choose_patch.py
python cookbook/22_environments/23_code_fixes/patch_selection.py
python cookbook/22_environments/23_code_fixes/regression_tests.py
```
