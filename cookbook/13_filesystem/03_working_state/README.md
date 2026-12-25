# Working State

Each example starts two independent sessions against one SQLite file. The first session records a checkpoint or baseline. The second reads the file and uses it to decide what to do next. To reuse that state across processes, use a stable database path as in [Getting Started](../01_getting_started/basic.py).

## Files

- `basic.py`: a four-step task executed two steps per run. Each run reads `state/checkpoint.md` first, does the next steps, and updates the checkpoint. The second run starts from step 3 without being told anything.
- `last_seen_monitor.py`: a monitor comparing current readings against `state/last-run.md`. Run 1 records a baseline, run 2 reports exactly what changed and updates the file.

## When to use

- Multi-run tasks such as migrations, audits and backfills, meaning anything you would checkpoint in a job queue, done by an agent instead.
- Restart-proof deployments, using the same pattern with one pinned, shared database, as above.
- Monitors and watchers that alert on change, where the last-seen value is agent working state rather than user memory.
- For exact record-set dedupe (which items did I already process?), use [`02_durable_records/`](../02_durable_records/) instead, since `check_lines` is built for that. For the basics of attaching FileSystem, see [`01_getting_started/`](../01_getting_started/).

## Run

From the repository root, install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Agent runs send sample content to OpenAI and can incur charges. The files remain under `tmp/` for inspection.

```bash
python cookbook/13_filesystem/03_working_state/basic.py
python cookbook/13_filesystem/03_working_state/last_seen_monitor.py
```

Try a Tuesday checkout reading of 215 ms and compare the alert with the original example.
