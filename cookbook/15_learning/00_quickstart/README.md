# Learning across sessions

Give Alice a name and an answer preference, then ask what the agent remembers
in a new conversation. Follow the [setup guide](../README.md#setup) from
the repository root.

## Start with automatic learning

Set `OPENAI_API_KEY`. These conversations and background extraction can incur
charges. [always_learn.py](always_learn.py) uses `learning=True` and keeps its
database in `tmp/learning.db`.

```bash
python cookbook/15_learning/00_quickstart/always_learn.py
```

Look for Ali in the profile and concise answers in the saved memories. The
follow-up has a new session ID and the same user ID. Change just the second
user ID to see what a different user receives.

## Inspect the context offline

[compare_users.py](compare_users.py) writes one fact directly into an in-memory
store. It prints a preference for diagrams for Charlie and an empty context
for Sam. It needs no API key.

```bash
python cookbook/15_learning/00_quickstart/compare_users.py
```

## Let the agent choose

[agentic_learn.py](agentic_learn.py) gives the agent tools to decide what to
save. Compare the profile and memories with automatic learning. A model can
skip a tool call.

```bash
python cookbook/15_learning/00_quickstart/agentic_learn.py
```

## Share a lesson across users

[share_a_lesson.py](share_a_lesson.py) uses local Chroma and OpenAI embeddings.
Check the saved lesson, then see whether the second engineer's answer mentions
data transfer costs. Use public sample data because the store spans users.

```bash
python cookbook/15_learning/00_quickstart/share_a_lesson.py
```
