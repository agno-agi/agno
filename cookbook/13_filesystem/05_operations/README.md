# Inspect files and recover storage

Run these scripts from the repository root with `agno` and `sqlalchemy` installed.
Each uses a fresh SQLite database under `tmp/` and runs without an API key.

```bash
python cookbook/13_filesystem/05_operations/inspect_files.py
python cookbook/13_filesystem/05_operations/quota_recovery.py
```

[inspect_files.py](inspect_files.py) lists files and usage, reads a saved checkpoint
and seeds the log. Look for `kite-os-release` among the known IDs and
`brand-new-story` among the missing ones.

[quota_recovery.py](quota_recovery.py) fills one file and then the whole namespace.
It rotates to a new file and deletes an expired sample partition before retrying.
Keep it on the sample database. Change `RETENTION_DAYS` to 3 to see the script
stop when no partition can be removed.
