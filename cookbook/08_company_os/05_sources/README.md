# Read a release twice

The release notes change after the first scan. You still want one task to
explain the Python version check. Try this with Agno and SQLAlchemy from
the repository root. The example uses a temporary Markdown file and SQLite
database. It needs no API key.

```bash
.venvs/demo/bin/python cookbook/08_company_os/05_sources/heartbeat.py
```

Each scan discovers the page and reads its current content. The proposal
uses the page link and hash as evidence. Its `proposal_key` identifies
the requested work within this Source. Both scans print the first run ID
and the backlog contains one task.

Change the key to `f"python-version-check-{scan}"` to give each scan
a separate task. For a scheduled scan, try the
[weekly review](../06_routines/#review-a-goal-on-a-schedule).
