# Operations

Both recipes use a fresh sample SQLite database under `tmp/`. Run them from the repository root with Agno and SQLAlchemy installed. The quota example deletes an expired sample partition. Keep it on the example database.

## Files

- `quota_recovery.py`: hits both caps on purpose, per-file and per-namespace, shows the exact error strings the agent would see, and recovers the way those errors suggest, by starting a new partition and deleting partitions you no longer need.
- `inspect_files.py`: point a script at the same backend an agent uses, then list files, measure usage, read state, and seed records the agent will dedupe against on its next run.

## When to use

- An agent's writes started failing and you want to see and fix its store: `quota_recovery.py`.
- Ops scripts, tests, and migrations that read or seed an agent's files without running the agent: `inspect_files.py`.
- To build the store these recipes operate on, start at [`01_getting_started/`](../01_getting_started/). The record-log layout being inspected comes from [`02_durable_records/`](../02_durable_records/).

## Run

```bash
python cookbook/13_filesystem/05_operations/quota_recovery.py
python cookbook/13_filesystem/05_operations/inspect_files.py
```

No environment variables required, since neither file uses a model.

Run the quota example with a longer retention window and observe which files it can retire.
