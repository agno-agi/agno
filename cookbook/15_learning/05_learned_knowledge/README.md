# Shared knowledge

Set up [PostgreSQL with pgvector](../README.md#shared-knowledge) first. Compare `AGENTIC`, which lets the model decide when to save, with `PROPOSE`, which asks it to wait for a reply. Enforce approvals separately if a save must require confirmation.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [save_and_search.py](save_and_search.py)

Save two reusable lessons in PgVector and search for them in a later conversation.

```bash
.venvs/demo/bin/python cookbook/15_learning/05_learned_knowledge/save_and_search.py
```

### [confirm_before_saving.py](confirm_before_saving.py)

Ask the model to propose a lesson and choose whether to save it. Press Enter to decline or type `yes` to approve the proposal. Compare the tools before and after your reply. `save_learning` is available on both turns, so the model can save early. Shared search results can include lessons from previous runs.

```bash
.venvs/demo/bin/python cookbook/15_learning/05_learned_knowledge/confirm_before_saving.py
```
