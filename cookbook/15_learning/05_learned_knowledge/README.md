# Shared knowledge

Set up [PostgreSQL with pgvector](../README.md#shared-knowledge) first. Compare the agent’s own choice to save with a prompt asking it to wait for a reply. PROPOSE asks the model to wait for a reply. Enforce approvals separately if a save must require confirmation.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_agentic_mode.py](01_agentic_mode.py)

Save two reusable lessons in PgVector and search for them in a later conversation.

```bash
.venvs/demo/bin/python cookbook/15_learning/05_learned_knowledge/01_agentic_mode.py
```

### [02_propose_mode.py](02_propose_mode.py)

Ask the model to propose a lesson and choose whether to save it. Press Enter to decline or type `yes` to approve the proposal. Compare the tools before and after your reply. `save_learning` is available on both turns, so the model can save early. Shared search results can include lessons from previous runs.

```bash
.venvs/demo/bin/python cookbook/15_learning/05_learned_knowledge/02_propose_mode.py
```
