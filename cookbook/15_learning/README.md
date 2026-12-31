# Learning

Give an agent a preference in one conversation and ask what it remembers in the next. Start with [Alice’s example](00_quickstart/always_learn.py). The two conversations share a user ID and use different session IDs.

## Setup

From the repository root, use the [demo environment](../../scripts/demo_setup.sh). Set `OPENAI_API_KEY` and run the first example. It sends Alice's sample conversation to OpenAI. Agent responses and automatic extraction can both incur charges.

```bash
.venvs/demo/bin/python cookbook/15_learning/00_quickstart/always_learn.py
```

Look for Alice’s profile and memories between the two responses. Try changing the user ID on the second request.

For a local example without a key or a model call, compare two users’ in-memory contexts.

```bash
.venvs/demo/bin/python cookbook/15_learning/00_quickstart/compare_users.py
```

For a smaller environment, install [uv](https://docs.astral.sh/uv/) and run `./cookbook/15_learning/setup_venv.sh` from the repository root. Substitute `.venvs/learning/bin/python` for `.venvs/demo/bin/python` in the commands. The setup installs this checkout and its Learning dependencies.

Most scripts use OpenAI. The Claude example uses `ANTHROPIC_API_KEY`. Use sample data. The first example reuses `tmp/learning.db`. Other local databases live under `tmp/learning/`. Repeated runs can recall earlier data.

## Choose an example

- [Learning across sessions](00_quickstart/) · 4 examples
- [Learning stores](01_basics/) · 9 examples
- [User profiles](02_user_profile/) · 3 examples
- [Session context](03_session_context/) · 2 examples
- [Entity memory](04_entity_memory/) · 2 examples
- [Shared knowledge](05_learned_knowledge/) · 2 examples
- [Learning variations](06_variations/) · 3 examples
- [Assistant patterns](07_patterns/) · 3 examples
- [Custom learning stores](08_custom_stores/) · 2 examples
- [Decision logs](09_decision_logs/) · 2 examples
- [Inspect learning in AgentOS](10_agent_os/) · 3 examples
- [Compose learning by hand](11_composition/) · 4 examples

## What gets saved

| Store | Example question |
| --- | --- |
| User profile | What should I call this user? |
| User memory | How does this user like answers formatted? |
| Session context | Which steps of this plan are complete? |
| Entity memory | Who owns this project? |
| Learned knowledge | What solution can help another user? |
| Decision log | Why did we choose this database and how did it work out? |

Start with `learning=True` for a profile and user memories. Use `LearningMachine` to select stores and configure extraction. In `ALWAYS` mode extraction starts in parallel with the agent’s response and uses the messages available at the start of the run. In `AGENTIC` mode the agent decides when to call learning tools. For shared lessons, `PROPOSE` asks the model to seek confirmation first.

## Shared knowledge

The quickstart uses SQLite. [Share a lesson](00_quickstart/share_a_lesson.py) adds local Chroma. For `01_basics/shared_knowledge.py`, `05_learned_knowledge/`, `07_patterns/support_agent.py` and `10_agent_os/`, use a dedicated PostgreSQL database with pgvector. These examples send text to OpenAI for embeddings and can share saved lessons across users.

Set `LEARNING_DB_URL` to your own disposable database, or start the example database with Docker if port 5532 and the `pgvector` container name are free.

```bash
./cookbook/scripts/run_pgvector.sh
```

The default URL is `postgresql+psycopg://ai:ai@localhost:5532/ai`. The script uses a persistent Docker volume and publishes the port. Use it only on a trusted development machine.
