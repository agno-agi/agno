# Regenerate a team summary

[Revise a city brief](01_regenerate.py) after the weather and population members return their sample data. The first answer covers both topics. The revision asks for the weather only.

Run from the repository root in an activated environment with `OPENAI_API_KEY` set privately. OpenAI requests can incur charges. SQLite holds the session in memory until the script exits.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/24_regenerate/01_regenerate.py
```

`regenerate=True` removes the leader’s last answer from the new request and keeps the earlier delegation results. The leader can reuse them or delegate again. The printed member rows show which team run created them. The leader uses `store=False` to replay the selected local messages without continuing a stored OpenAI response.

Compare the two run IDs and look for the original ID after `Regenerated from`. The original stays in storage with status `REGENERATED` and drops out of subsequent history. The new run has its own metrics. Try adding `replace_original=False` to `acontinue_run()` to leave both versions visible.

See [team checkpoints](../23_checkpointing/) for recovery after an interruption.
