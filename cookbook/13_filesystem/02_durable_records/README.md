# Process new records

Check incoming IDs with `check_lines`, then use `append_file` with `unique=True`
to record the IDs handled in this run. Both tools must use the same directory.

- [triage_tickets.py](triage_tickets.py) runs two overlapping batches. The second batch adds only TICKET-103. Try adding TICKET-104 to that batch.
- [radar_news_delta.py](radar_news_delta.py) simulates two days of news. The second brief should include two new stories. Each day has its own log under `seen/`.

Each script creates a fresh database. Use a stable database for a recurring job.
A unique append prevents duplicate log entries. Two workers can still check the
same ID before either writes it. Use a transactional claim or an idempotent
operation for work that must happen only once.

## Run

Install `agno`, `openai` and `sqlalchemy`, set `OPENAI_API_KEY` and run from the repository root. The examples send sample data to OpenAI and can incur charges. Look under `tmp/` for the SQLite files.

```bash
python cookbook/13_filesystem/02_durable_records/triage_tickets.py
python cookbook/13_filesystem/02_durable_records/radar_news_delta.py
```
