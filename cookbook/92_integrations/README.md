# Integrations

Try storing a name and a hobby in an embedded SurrealDB database. Run these commands from the repository root in an activated environment. You can follow along without credentials, a server or a model.

```bash
uv pip install agno surrealdb==2.0.0
python cookbook/92_integrations/surrealdb/standalone_memory_surreal.py
```

The script deletes the hobby and updates the name. Look for `After: ['Jane Mary Doe']`. Change the hobby and run it again. Each run starts with an empty database.

## Choose an integration

Read the guide for setup and costs before running a script.

| Guide | First script | What to try |
| --- | --- | --- |
| [AgentSystems Notary](agentsystems_notary/) | [record_run.py](agentsystems_notary/record_run.py) | Preview where a run summary and its receipt go. Only `--publish` writes data and publishes a permanent receipt. |
| [Discord](discord/) | [basic.py](discord/basic.py) | Ask a follow-up in a thread. Use a private test channel because the bot can reply without a mention. |
| [Parallel](parallel/) | [competitive_intel_monitor.py](parallel/competitive_intel_monitor.py) | Preview a competitor monitor for free. Only `--create` schedules recurring work. |
| [Scenario](scenario/) | [vegetarian_recipe.py](scenario/vegetarian_recipe.py) | Let a simulated diner and a judge test a chef over multiple turns. All three roles use paid model calls. |
| [SurrealDB](surrealdb/) | [standalone_memory_surreal.py](surrealdb/standalone_memory_surreal.py) | Update a sample profile, then try searching memories by date. |

## Related examples

- [Observability](../24_observability/) traces agent, team and workflow runs.
- [Memory providers](../14_memory/05_integrations/) covers Mem0, Memori and Zep.
- [Knowledge integrations](../11_knowledge/05_integrations/rag/) covers retrieval and reranking.
- [A2A](../05_agent_os/15_a2a/) shows how to serve and call remote agents.
