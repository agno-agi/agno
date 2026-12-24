# Save and reopen a baseline

Install `agno` and run from the repository root. [Open the sample](reload_baseline.py) without a key. Look for three passes from four attempts.

```bash
python cookbook/22_environments/_13_saved_baselines/reload_baseline.py
```

## Collect your own results

Install `openai` and set `OPENAI_API_KEY`. Pick one command. Both run two [packing tasks](_packing.py) twice, so expect four model attempts and potential charges. The saved JSON includes full prompts and responses. Each command prints a fresh temporary path. Store a copy privately before the system clears the temporary folder.

```bash
python cookbook/22_environments/_13_saved_baselines/basic.py
python cookbook/22_environments/_13_saved_baselines/async_save_load.py
```

[Save a result](basic.py) writes a baseline. [Use an event loop](async_save_load.py) also reopens it and compares the summaries. Give the printed path to `reload_baseline.py` or an [export example](../_10_export_sft/). Live scores may differ from the synthetic ones, including a run that leaves no mixed results to export.

[Compare two compatible results](../_14_environment_diff/) to see which tasks changed.
