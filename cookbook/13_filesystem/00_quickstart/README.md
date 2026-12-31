# Track links in SQLite

A news digest has already covered links A and B. Today's feed contains A and C.
Use [track_links.py](track_links.py) to find the new link and record it once.

From the repository root, with `agno` and `sqlalchemy` installed, run

```bash
python cookbook/13_filesystem/00_quickstart/track_links.py
```

The first check finds A and lists C as missing. The final log has three lines
and the second check prints `Still missing: []`. Each run creates a fresh
SQLite file under `tmp/filesystem/`. You can run it offline without an API key.

Add a fourth URL to `incoming`. Both new links should appear in the log.
The next example [reopens a saved decision](../01_getting_started/remember_decision.py)
across two processes.
