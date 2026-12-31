# Keep the guide and its review history together

These three scripts use separate temporary SQLite databases. Install Agno,
SQLAlchemy and aiosqlite. Run from the repository root without an API key.

## Record a decision

```bash
.venvs/demo/bin/python cookbook/08_company_os/08_files/manage_playbook.py
```

The Goal's status page moves from a draft at version 1 to a request for
review at version 2. The decision log explains why publication is on hold.
Change the reasoning and run it again. The page contents stay the same.

## Resolve a conflicting edit

```bash
.venvs/demo/bin/python cookbook/08_company_os/08_files/resolve_edit_conflict.py
```

Two people read the same version of a page. A reviewer records the Windows
result before Alice adds macOS. The async manager refuses Alice's stale
version. The script reads the latest page and appends her result to it.
Version 3 should include Linux, Windows and macOS.

Try changing the reviewer's Windows result. Check that Alice's edit keeps it.

## Find and attach a page

```bash
.venvs/demo/bin/python cookbook/08_company_os/08_files/company_file_tree.py
```

The [file tree example](company_file_tree.py) saves release guidance under
`wiki/`, research under `goals/docs/` and a draft under `tasks/`. Search
finds the research and the draft. Only the two lines of guidance are
attached to the task. Try changing the search term from `installation` to
`migration` and compare the match with the attachment.

This is a direct database example. In chat, a person confirms changes to
shared wiki pages and Goal objectives. See the [file reference](reference.md)
for permissions, version checks and the context sent when a task starts.
