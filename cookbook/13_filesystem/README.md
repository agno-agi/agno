# FileSystem

Use FileSystem when an agent needs to pick up where it left off. A news digest
can keep a log of links it covered. A migration can record its last completed step.
Use memory for user preferences, session state for a conversation and knowledge
for reference material.

## Start here

With `agno` and `sqlalchemy` installed, run this from the repository root.
It uses local SQLite and needs no API key.

```bash
python cookbook/13_filesystem/00_quickstart/track_links.py
```

Look for the missing link in the first check, then find it in the updated log.
The agent examples also require `openai` and `OPENAI_API_KEY`. They send sample
data to OpenAI and can incur charges. The operations examples run offline.

## Examples

| Section | What to try |
| --- | --- |
| [Quickstart](00_quickstart/) | Check a batch of links and append the new ones. |
| [Getting started](01_getting_started/) | Save a decision, reopen it in another process and try a local directory. |
| [Durable records](02_durable_records/) | Triage overlapping ticket batches or compare two days of news. |
| [Working state](03_working_state/) | Resume a migration or report changes in service latency. |
| [Namespaces](04_namespaces/) | Separate users' files or share a log with a read-only agent. |
| [Operations](05_operations/) | Inspect a store and recover from file and storage limits. |

## Choose a store

Pass a `SqliteDb` for local runs or a `PostgresDb` for a shared deployment.
Reuse the same database and namespace across runs to preserve state. Most
examples create fresh databases so you can repeat the exercise.

Give each agent one toolkit for file operations. FileSystem, Workspace,
FileTools and PythonTools can register the same names, including `read_file`
and `write_file`. Agno keeps the first registration for each name, so mixing
toolkits can send reads and writes to different stores. If you need two
stores, give the second one to a separate agent.
