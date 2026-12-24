# Learning across sessions

Look for Alice’s name and preferred name in the profile and her preference for concise answers in memory. The first script keeps SQLite data in `tmp/learning.db`. Try changing the user ID for the second conversation. The third script uses local Chroma and sends text to OpenAI for embeddings.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [01_always_learn.py](01_always_learn.py)

Share a preference in one session and see what the agent recalls in another.

```bash
.venvs/demo/bin/python cookbook/15_learning/00_quickstart/01_always_learn.py
```

### [02_agentic_learn.py](02_agentic_learn.py)

Let the agent choose which profile fields and preferences to save.

```bash
.venvs/demo/bin/python cookbook/15_learning/00_quickstart/02_agentic_learn.py
```

### [03_learned_knowledge.py](03_learned_knowledge.py)

Teach one user’s lesson to another using local Chroma storage and OpenAI embeddings.

```bash
.venvs/demo/bin/python cookbook/15_learning/00_quickstart/03_learned_knowledge.py
```
