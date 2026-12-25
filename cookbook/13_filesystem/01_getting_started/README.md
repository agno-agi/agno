# Getting Started

Give a note-taking agent a place to store decisions. Pass the file tools to the agent and include the text returned by `fs.instructions()` in its instructions. Run the first example twice from the same working directory. The second process opens the same database with a fresh conversation.

## Files

- `basic.py`: write a note in run 1, recall it in run 2. This file deliberately reuses one database file across invocations, so **run it twice**. Durability across processes is the whole point. The note stays in `tmp/filesystem/getting_started.db`. Change the filename to start a new store.
- `standalone.py`: FileSystem with no `Agent` import at all. Seed, read, append, check membership, and measure usage from plain Python. Runs with no API keys.
- `local_backend.py`: pass a `LocalFileSystem` instead of a database and the agent code does not change. Prints the on-disk tree so you can see the files with ordinary shell tools. Uses a fresh per-run root directory under `tmp/`.

## When to use

- Any agent that should remember its own work between runs. Start here.
- Seeding or reading an agent's files from scripts and tests: `standalone.py`.
- Local development where you want to `cat` the store: `local_backend.py`.
- For the record-keeping dedupe pattern, continue to [`02_durable_records/`](../02_durable_records/). For per-user isolation, see [`04_namespaces/`](../04_namespaces/).

## Run

From the repository root, install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Agent runs send sample content to OpenAI and can incur charges. The files remain under `tmp/` for inspection.

```bash
python cookbook/13_filesystem/01_getting_started/basic.py
python cookbook/13_filesystem/01_getting_started/basic.py   # yes, twice
python cookbook/13_filesystem/01_getting_started/standalone.py
python cookbook/13_filesystem/01_getting_started/local_backend.py
```

`basic.py` and `local_backend.py` require `OPENAI_API_KEY`; `standalone.py` needs no keys.

Change the saved decision in a new store and run the script twice again.
