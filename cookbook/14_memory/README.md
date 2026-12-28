# User memory

Store a preference for a user and recall it in a later conversation. The user ID
connects facts across sessions. The session ID identifies a particular conversation.

## Start locally

From the repository root, use the [demo environment](../../scripts/demo_setup.sh)
or install `agno` and `sqlalchemy`. This example needs no model or API key.

```bash
python cookbook/14_memory/00_quickstart/edit_profile.py
```

Look for Jane's name and tennis hobby, then her corrected name alone.
[Reopen a profile](00_quickstart/reopen_profile.py) to see what survives a new
database connection.

## Choose how to manage memory

| Section | What to try |
| --- | --- |
| [Quickstart](00_quickstart/) | Edit two facts in memory and read a saved preference from a second connection. |
| [Agents](01_agents/) | Compare automatic updates with an agent that chooses when to save or forget. |
| [Shared memory](02_shared_memory/) | Share a preference across agents and keep concurrent users separate. |
| [Memory manager](03_memory_manager/) | Extract facts, control the available tools and search by time or meaning. |
| [Optimization](04_optimization/) | Preview a summary or keep recent facts without applying changes. |
| [External providers](05_integrations/) | Connect a provider and inspect which commands write data. |

To run the two in-memory examples without a model, use

```bash
python cookbook/scripts/cookbook_runner.py cookbook/14_memory -r --batch
```

For another database, see the [SurrealDB examples](../92_integrations/surrealdb/).
