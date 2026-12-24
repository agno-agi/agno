# Find and restore a Goal

Use Agno and SQLAlchemy. This script creates a temporary SQLite database that
is removed on exit. Run it from the repository root without an API key.

```bash
.venvs/demo/bin/python cookbook/08_company_os/02_goals/manage_goals.py
```

Alice owns Documentation. Bob owns Support. Archiving Documentation hides it
from the default list, but `include_deleted=True` still finds it. Restoring it
brings both Goals back.

Try filtering `manager.list` for Bob before and after the archive.

## Archive a Goal and its work

```bash
.venvs/demo/bin/python cookbook/08_company_os/02_goals/cascading_archive.py
```

The guide and its tasks disappear when you archive their Goal. When you
restore it, only the current task returns. The obsolete draft was archived
separately, so it takes another call to restore it.

Try removing the first `delete_task` and the final `restore_task` calls.
Both tasks should return with the Goal. This example uses backlog tasks.
Resolve active work before archiving a Goal.
