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
