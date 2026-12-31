# Export passing conversations

Install `agno` and run from the repository root. These scripts use a [small synthetic baseline](../data/sample_rollouts.json) and need no model key. One task passed once and failed once. The other passed both times. The learning zone keeps the first task. The exporter keeps its one successful conversation.

```bash
python cookbook/22_environments/10_export_sft/export_conversations.py
python cookbook/22_environments/10_export_sft/passed_only.py
python cookbook/22_environments/10_export_sft/empty_zone_guard.py
```

- [Export a file](export_conversations.py) prints the location of a new temporary folder containing the JSONL and metadata. Copy the files if you want to keep them.
- [Inspect the rows](passed_only.py) prints the exported messages. Look for the answer 5 and one skipped failure. This temporary copy is removed on exit.
- [Guard an empty selection](empty_zone_guard.py) selects only perfect tasks and writes nothing. Add `--all-tasks` to include mixed results and create a fresh export.

Pass the path to a trusted [saved baseline](../13_saved_baselines/) as the first argument to any example. Files can contain private prompts and responses. A tool run or missing text can make a passing attempt ineligible for text export. Check the report before using the dataset. No training job runs.

Next, [inspect the provenance](../11_export_provenance/) or [load the conversations](../12_trainer_loader/).
