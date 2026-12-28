# Load conversations for a trainer

Use Python 3.10 or later with Pydantic 2 installed. Run these examples from the repository root. Both read a [single synthetic conversation](data/example.jsonl) by default. They work offline and do not start training.

```bash
python cookbook/22_environments/12_trainer_loader/load_messages.py
python cookbook/22_environments/12_trainer_loader/validate_messages.py
```

[Read the messages](load_messages.py) streams the file line by line and prints each role and its content. Use a trusted input suitable for display.

[Validate the file](validate_messages.py) expects one `messages` array per row. Each message needs a known role and nonblank text. A conversation must contain a user message and finish with an assistant response. Extra fields fail validation. Try removing the last answer from a copy to see a row number in the error.

Pass a JSONL path as the first argument to either command to use an [exported file](../10_export_sft/). Keep its [metadata](../11_export_provenance/) for later review. This check covers the message shape only. A trainer may have other requirements.
