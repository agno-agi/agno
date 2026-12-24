# Keep the guide and its review history together

These two scripts use separate temporary SQLite databases. Install Agno,
SQLAlchemy and aiosqlite. Run from the repository root without an API key.

## Record a decision

```bash
.venvs/demo/bin/python cookbook/08_company_os/09_files/manage_playbook.py
```

The Goal's status page moves from a draft at version 1 to a request for
review at version 2. The decision log explains why publication is on hold.
Change the reasoning and run it again. The page contents stay the same.

## Resolve a conflicting edit

```bash
.venvs/demo/bin/python cookbook/08_company_os/09_files/resolve_edit_conflict.py
```

Two people read the same version of a page. A reviewer records the Windows
result before Alice adds macOS. The async manager refuses Alice's stale
version. The script reads the latest page and appends her result to it.
Version 3 should include Linux, Windows and macOS.

Try changing the reviewer's Windows result. Check that Alice's edit keeps it.
