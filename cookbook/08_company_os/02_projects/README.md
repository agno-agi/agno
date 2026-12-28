# Publish an updated guide

A Project has a finish line. Here it ends when the new instructions go live.
Install Agno and SQLAlchemy and run from the repository root.
The SQLite database is temporary. No model or API key is needed.

```bash
.venvs/demo/bin/python cookbook/08_company_os/02_projects/manage_projects.py
```

The guide moves from `proposed` to `active` to `done`. After you archive it,
only the walkthrough remains visible. Restoring the guide preserves its
completed status.

Try changing the owner in `list_projects` to see Bob's project instead.
