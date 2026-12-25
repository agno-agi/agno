# Storage reference

## Inspect a migration in memory

The [MigrationManager example](migrations.py) stores two drafts as separate runs. It downgrades the session table to 2.5.6, then upgrades it to 3.0.0. The downgrade removes the runs table. Keep the database URL in memory so the exercise only affects the sample data.

Run from the repository root in an activated environment.

```bash
uv pip install -U "agno[sqlite]"
python cookbook/99_docs/reference/migrations.py
```

Look for `first` and `second` in the session JSON and then in separate rows. Add another draft to the list and check the order after both steps. The database disappears when the program exits.

See the [MigrationManager reference](https://docs.agno.com/reference/storage/migrations) for version selection and limitations. Test production changes on a disposable copy first and keep a restorable backup. Some migrations cannot be reversed.
