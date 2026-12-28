# Trace an exported answer

Install `agno` and run from the repository root. Both examples use the [sample baseline](../data/sample_rollouts.json) offline. Supply a trusted [saved baseline](../13_saved_baselines/) as the first argument to inspect your own results.

```bash
python cookbook/22_environments/11_export_provenance/read_provenance.py
python cookbook/22_environments/11_export_provenance/inspect_sidecar.py
```

[Find the files](read_provenance.py) writes the JSONL and its `.meta.json` sidecar to a fresh temporary folder. Look for one conversation, the sample environment and policy identifiers. Copy both files if you want to keep them.

[Trace the score](inspect_sidecar.py) exports to a temporary folder that closes on exit. Look for the second attempt at `cartons` with index 1, answer 5 and score 1. The exporter puts the rows in the same order in both files.

Keep the pair together in trusted storage. The sidecar records scores and fingerprints but cannot detect a replacement file with the same number of rows. The [trainer loader](../12_trainer_loader/) only needs the JSONL.
