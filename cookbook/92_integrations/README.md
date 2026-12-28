# Integrations

Choose a script by the service you want to connect. Run commands from the
repository root after [setting up the demo environment](../../scripts/demo_setup.sh).

| Goal | Start here | What it does |
| --- | --- | --- |
| Research a question | [Parallel](parallel/) | Searches the web, extracts pages and builds a cited report |
| Store memories | [SurrealDB](surrealdb/) | Writes and retrieves sample user memories in a local database |
| Answer messages | [Discord](discord/) | Replies in threads or direct messages, even without a mention |
| Preview a run audit | [AgentSystems Notary](agentsystems_notary/) | Shows the destinations before optional permanent publication |
| Test a conversation | [Scenario](testing/) | Simulates a diner and checks the chef’s vegetarian recipe across turns |

Start with [manual memory operations](surrealdb/standalone_memory_surreal.py)
using [embedded SurrealDB](surrealdb/#try-a-manual-update).
This example adds, deletes and replaces sample records in memory without
a separate server, credentials or model calls.

```bash
uv pip install --python .venvs/demo/bin/python surrealdb==2.0.0
.venvs/demo/bin/python cookbook/92_integrations/surrealdb/standalone_memory_surreal.py
```

Look for Jane's updated name. Change the sample hobby and check which memory
the script removes. Other examples can incur model or service charges, post
messages or create scheduled monitors. Read the service-specific setup first.

## Related examples

- [Observability](../24_observability/) traces agent, team and workflow runs.
- [Memory providers](../14_memory/05_integrations/) covers Mem0, Memori and Zep.
- [Knowledge integrations](../11_knowledge/05_integrations/rag/) covers retrieval and reranking.
- [A2A](../05_agent_os/15_a2a/) shows how to serve and call remote agents.
