# User memory

Save a fact during one conversation and retrieve it in a later session. You can let the agent update memory automatically, let it choose when to use memory tools or control the records yourself.

## Try it locally

Use the [demo environment](../../scripts/demo_setup.sh) from the repository root. This first example uses a temporary SQLite database and needs no model credentials.

```bash
.venvs/demo/bin/python cookbook/14_memory/memory_manager/01_standalone_memory.py
```

Look for Jane's original name and tennis hobby, then her corrected name alone. Try changing the stored hobby.

For a second local check, compare the oldest and newest records with
[chronological search](memory_manager/04_memory_search.py). The runner
uses the default arguments for both scripts and skips model calls.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/14_memory -r --batch
```

## Try an agent

Set `OPENAI_API_KEY` before running any of the eight agent examples below. Each sends prompts and relevant memories to OpenAI. Memory extraction can make additional paid requests. Use sample data. Scripts 03 and 08 also send queries to web search services.

```bash
.venvs/demo/bin/python cookbook/14_memory/01_agent_with_memory.py
```

The first session introduces a hiking habit. The second session uses the same user ID to ask about it. Compare the memories before and after switching to soccer. Change the second session's user ID to see which context the agent loses.

| Example | What to look for |
| --- | --- |
| [Automatic updates](01_agent_with_memory.py) | A preference recalled across two sessions |
| [Agentic updates](02_agentic_memory.py) | Which requests cause the agent to add, update or delete one memory |
| [Shared memory](03_agents_share_memory.py) | A research agent reads a preference saved by an interviewer |
| [Capture instructions](04_custom_memory_manager.py) | The saved preference should omit a name. Inspect the result before relying on it |
| [Multiple users](05_multi_user_multi_session_chat.py) | Three people ask the same question in fresh sessions |
| [Concurrent conversations](06_multi_user_multi_session_chat_concurrent.py) | The same pattern using concurrent async runs |
| [Shared history](07_share_memory_and_history_between_agents.py) | Two agents continue the same conversation using a shared session ID |
| [Memory and search tools](08_memory_tools.py) | A trip plan grounded in stored interests and web results |

The file-backed examples write separate SQLite files under `tmp/`. Each run uses fresh sample IDs and leaves the previous records intact. The deletion example uses an in-memory database that disappears when the process exits.

## Explore further

- [Memory manager](memory_manager/README.md) covers direct edits, search and capture rules.
- [Memory optimization](optimize_memories/README.md) previews a summary or the latest two records.
- [External providers](integrations/README.md) explains which scripts write to other services.
- [SurrealDB](../92_integrations/surrealdb/README.md) shows the same manager operations with a different database.
