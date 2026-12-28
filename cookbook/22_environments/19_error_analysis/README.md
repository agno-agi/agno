# Error Analysis

Separate wrong answers from attempts that could not be scored. A pass-rate denominator
contains completed, scored attempts only; provider failures, timeouts, pauses, and
scorer exceptions remain visible as unscored evidence.

## Files

- `inspect_unscored.py` — run a difficult task beside a deliberately unscorable row, then inspect
  `errors()` and the scored/unscored totals.
- `scorer_errors.py` — show that a verifier exception is captured per attempt instead
  of aborting the batch.
- `stop_reasons.py` — count the public `StopReason` values retained on every
  `AttemptResult`.

## When to use

Use these patterns when a low pass rate might really be an infrastructure problem, or
when a custom scorer is still being hardened. Inspect errors before using the reports
in [`20_report_drilldown/`](../20_report_drilldown/) or exporting any dataset.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
The scorer errors in these examples are deliberate and
local; they do not manufacture provider failures.

```bash
.venvs/demo/bin/python cookbook/22_environments/19_error_analysis/inspect_unscored.py
.venvs/demo/bin/python cookbook/22_environments/19_error_analysis/scorer_errors.py
.venvs/demo/bin/python cookbook/22_environments/19_error_analysis/stop_reasons.py
```
