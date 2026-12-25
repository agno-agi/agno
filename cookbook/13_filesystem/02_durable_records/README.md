# Durable Records

Check incoming IDs with `check_lines`, then use `append_file` with `unique=True` to record the IDs handled in this run. Both tools must use the same directory. The first run creates a log. The second sees which records are already there.

The examples expose just these two tools. A unique append prevents duplicate log entries. Two workers can still check the same ID before either writes it. Use a transactional claim or an idempotent operation for work that must happen only once.

## Files

- `basic.py`: the minimal loop. Two passes over overlapping ticket batches, where the second pass acts only on the new ticket.
- `radar_news_delta.py`: two simulated days of a news brief. Run 1 briefs everything. Run 2 sees an expanded feed and briefs only what is new, with records partitioned into one `seen/` file per date.

## When to use

- Recurring jobs that must report only what is new: news digests, changelog watchers, inbox triage.
- Crawlers and monitors keeping a visited-set: URLs fetched, IDs processed, sources read.
- Any "have I already handled this exact item?" question, matched on exact lines rather than similarity. To checkpoint partial progress through one long task instead, see [`03_working_state/`](../03_working_state/). For getting started with FileSystem itself, see [`01_getting_started/`](../01_getting_started/).

## Run

From the repository root, install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Agent runs send sample content to OpenAI and can incur charges. The files remain under `tmp/` for inspection.

```bash
python cookbook/13_filesystem/02_durable_records/basic.py
python cookbook/13_filesystem/02_durable_records/radar_news_delta.py
```

Both files use a fresh per-run SQLite file so repeated demo runs start clean. A real scheduled deployment pins one fixed, shared database. With a new store per process it would re-report everything, which is the bug this pattern exists to fix.

Add a fourth ticket to the second batch and inspect the final log.
