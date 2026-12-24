# Shared knowledge

Set up [PostgreSQL with pgvector](../README.md#shared-knowledge) first. Compare what gets saved automatically by the agent with what gets saved after the user confirms. PROPOSE asks the model to wait for a reply. Enforce approvals separately if a save must require confirmation.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_agentic_mode.py](01_agentic_mode.py)

Save two reusable lessons in PgVector and search for them in a later conversation.

```bash
.venvs/demo/bin/python cookbook/15_learning/05_learned_knowledge/01_agentic_mode.py
```

### [02_propose_mode.py](02_propose_mode.py)

Ask for confirmation before saving a lesson. The model decides whether to follow the request.

```bash
.venvs/demo/bin/python cookbook/15_learning/05_learned_knowledge/02_propose_mode.py
```
