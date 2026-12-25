# API reference examples

## Inspect a migration in memory

The [MigrationManager example](migrations.py) stores two drafts as separate runs. It downgrades the session table to 2.5.6, then upgrades it to 3.0.0. The downgrade removes the runs table. Keep the database URL in memory so the exercise only affects the sample data.

Run from the repository root in an activated environment.

```bash
uv pip install -U "agno[sqlite]"
python cookbook/99_docs/reference/migrations.py
```

Look for `first` and `second` in the session JSON and then in separate rows. Add another draft to the list and check the order after both steps. The database disappears when the program exits.

See the [MigrationManager reference](https://docs.agno.com/reference/storage/migrations) for version selection and limitations. Test production changes on a disposable copy first and keep a restorable backup. Some migrations cannot be reversed.

## Read a file through its reference

[media_reference.py](media_reference.py) saves a short note in a temporary folder. The printed reference carries the storage key and source metadata. The second line comes from reading the file with the restored key.

```bash
python cookbook/99_docs/reference/media_reference.py
```

## Compare two retrieval settings

[recency.py](recency.py) reranks two notices locally. The latest Friday hours should move to the top. Change `weight` to zero and compare the order.

```bash
python cookbook/99_docs/reference/recency.py
```

[hyde.py](hyde.py) prints the question and the hypothetical passage that would go to a retriever. Install `openai` and set `OPENAI_API_KEY` first. This makes a model call and can incur charges. The passage is a search aid and may contain invented details.

```bash
python cookbook/99_docs/reference/hyde.py
```
