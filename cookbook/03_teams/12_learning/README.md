# Team Learning

Choose which information a team keeps across sessions and when it saves new information.

## Prerequisites

Run `./scripts/demo_setup.sh` from the repository root and set `OPENAI_API_KEY`. Model and embedding requests can incur charges. The examples use PostgreSQL (`./cookbook/scripts/run_pgvector.sh`) and retain data between runs, except for example 05.

## Review a launch with saved lessons

[Team learned knowledge](05_team_learned_knowledge.py) uses in-memory sessions and a temporary LanceDB index. No database service is required. The first two sessions ask the team to save operating practices. Check the printed lessons before the third session asks the two engineers to review a launch.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow
.venvs/demo/bin/python cookbook/03_teams/12_learning/05_team_learned_knowledge.py
```

Look for PgBouncer and Kubernetes resource limits in the review. Remove the second session and compare the advice. The script removes its temporary index on exit.

## Files

| File | Description |
|------|-------------|
| [01_team_always_learn.py](01_team_always_learn.py) | Capture profile details and memories automatically with `learning=True` |
| [02_team_configured_learning.py](02_team_configured_learning.py) | Configure independent `ALWAYS` and `AGENTIC` store modes |
| [03_team_entity_memory.py](03_team_entity_memory.py) | Track people, projects and relationships |
| [04_team_session_planning.py](04_team_session_planning.py) | Track a multi-step goal in session context |
| [05_team_learned_knowledge.py](05_team_learned_knowledge.py) | Save and apply operating practices across three sessions |
| [06_team_decision_log.py](06_team_decision_log.py) | Log team decisions for later review |
| [07_team_user_profile.py](07_team_user_profile.py) | Recall a user's profile in a second session |
| [08_team_user_memory.py](08_team_user_memory.py) | Remember a user's business situation and constraints |
| [09_team_async_learning.py](09_team_async_learning.py) | Store team learnings with asynchronous PostgreSQL calls |
| [10_team_agentic_learning.py](10_team_agentic_learning.py) | Let a team decide when to update user memories |

## Start with automatic learning

```bash
.venvs/demo/bin/python cookbook/03_teams/12_learning/01_team_always_learn.py
```
