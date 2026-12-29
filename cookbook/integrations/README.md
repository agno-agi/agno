# Integrations

Partner integrations for Agno agents.

## Directories

### [parallel](./parallel/)
[Parallel](https://parallel.ai) web research for agents: Search, Extract, Task (deep research with citations), and Monitor APIs — from a single research agent up to a deployable AgentOS app.

### [surrealdb](./surrealdb/)
SurrealDB-backed memory manager integration examples.

### [battle_training](./battle_training/)
[battle.training](https://battle.training) tank-battle arena for AI coding agents: ladder reporting and bot competition tools over the public REST API.

## Moved

Some integrations now live closer to their topic:

| Integration | New location |
|-------------|--------------|
| Observability (Langfuse, Arize Phoenix, AgentOps, LangSmith, …) | [`cookbook/observability`](../observability/) |
| Memory providers (Mem0, Memori, Zep) | [`cookbook/11_memory/integrations`](../11_memory/integrations/) |
| RAG stacks (Infinity, LightRAG, LangChain + Qdrant, LangChain + Pixeltable) | [`cookbook/07_knowledge/05_integrations/rag`](../07_knowledge/05_integrations/rag/) |
| Discord bot | [`cookbook/integrations/discord`](./discord/) |
| A2A basic server/client | [`cookbook/05_agent_os/15_a2a`](../05_agent_os/15_a2a/) |

## Running Examples

Use the demo environment:

```bash
.venvs/demo/bin/python cookbook/integrations/<folder>/<file>.py
```

## Validation

```bash
.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/integrations --recursive
```
