# Resume work from a file

Each example starts two sessions against one SQLite database. The second session
reads the state left by the first. To keep the state across processes, use a
stable path as in [Remember a decision](../01_getting_started/remember_decision.py).

- [resume_migration.py](resume_migration.py) simulates four migration steps. Check `state/checkpoint.md` after each session. The second session should start at step three.
- [last_seen_monitor.py](last_seen_monitor.py) saves Monday's latencies and reports changes above 20 percent on Tuesday. Try lowering Tuesday's checkout reading to 215 ms and compare the alerts.

For a log of individual IDs, see [Durable records](../02_durable_records/).

## Run

Install `agno`, `openai` and `sqlalchemy`, set `OPENAI_API_KEY` and run from the repository root. The examples send sample data to OpenAI and can incur charges. Look under `tmp/` for the SQLite files.

```bash
python cookbook/13_filesystem/03_working_state/resume_migration.py
python cookbook/13_filesystem/03_working_state/last_seen_monitor.py
```
