# Stop a workshop workflow early

Return `StepOutput(stop=True)` when a later step would have nothing useful
to do. A stopped workflow can still finish with status `COMPLETED`. Look at
the printed steps to see which ones ran.

Activate the development environment at the repository root. The first four
examples use local data and need no API keys.

```bash
python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_basic.py
python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_basic.py --seats 24
```

The workshop has 24 guests. With only 20 seats, it stops before preparing
badges. Add `--group` to either command to put the capacity check and badges
in a single `Steps` group. A stop inside the group also skips the final step.

| Run from this directory | Default behavior | Try again with |
| --- | --- | --- |
| `python early_stop_condition.py` | A private workshop needs a host | `--host Ada` or `--public` |
| `python early_stop_loop.py` | The first missing name stops the loop before row three | `--complete` |
| `python early_stop_parallel.py` | Both checks can run, but a missing projector stops preparation | `--projector` |

## Skip an unnecessary model call

Run `python early_stop_report.py` from this directory. With no registrations,
the workflow stops before asking an agent to write a report. To generate a
report, install `openai`, set `OPENAI_API_KEY` and run
`python early_stop_report.py --guests 24`. That request can incur charges.
