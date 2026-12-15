# Learning across sessions

The agent learns about Alice in one session and recalls what it learned in another. SQLite keeps the profile and memories in `tmp/learning.db` between runs.

From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/08_learning/00_quickstart/01_always_learn.py
```

Look for Alice’s name and preferred name in the profile and her preference for concise answers in memory. The follow-up session uses the same `user_id`. Try a different name and preference with a new `user_id`.

## Files

- `01_always_learn.py`: Enable `learning=True` for automatic profile and memory extraction.
- `02_agentic_learn.py`: Configure AGENTIC mode for explicit profile and memory tool usage.
- `03_learned_knowledge.py`: Save and retrieve reusable learned knowledge across users.
