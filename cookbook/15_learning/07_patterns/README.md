# Assistant patterns

The personal assistant uses SQLite. The research assistant can send queries to a web search service. The support agent needs [PostgreSQL with pgvector](../README.md#shared-knowledge) and shares solutions across users. Keep private ticket details out of shared lessons.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [personal_assistant.py](personal_assistant.py)

Recall a family member across conversations and plan a visit.

```bash
.venvs/demo/bin/python cookbook/15_learning/07_patterns/personal_assistant.py
```

### [research_assistant.py](research_assistant.py)

Use saved research interests to personalize a second web search.

```bash
.venvs/demo/bin/python cookbook/15_learning/07_patterns/research_assistant.py
```

### [support_agent.py](support_agent.py)

Share a troubleshooting tip between two sample tickets using PgVector.

```bash
.venvs/demo/bin/python cookbook/15_learning/07_patterns/support_agent.py
```
