# Team learning

Share a fact in one session. Start a new one with the same user ID and inspect what the team remembered. The release plan keeps one session throughout so you can follow its progress.

## Start with automatic learning

Run `./scripts/demo_setup.sh` from the repository root and set `OPENAI_API_KEY` privately. Model requests, including delegation and learning, can incur charges. Use fictional input. The team may make different decisions each time it runs.

These eight examples use a temporary SQLite file. The team and its learning stores share the file for the duration of the script. The script removes it on exit.

```bash
uv pip install --python .venvs/demo/bin/python openai sqlalchemy
.venvs/demo/bin/python cookbook/03_teams/12_learning/01_team_always_learn.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/02_team_configured_learning.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/03_team_entity_memory.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/04_team_session_planning.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/06_team_decision_log.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/07_team_user_profile.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/08_team_user_memory.py
.venvs/demo/bin/python cookbook/03_teams/12_learning/10_team_agentic_learning.py
```

| Example | What to look for |
| --- | --- |
| [Automatic Learning](01_team_always_learn.py) | The team saves a name and a preference without an explicit memory request. Compare the printed profile and memories with the answer about transformers. |
| [Configure Learning Stores](02_team_configured_learning.py) | The profile and session summary update automatically. Look for `update_user_memory` in the first turn's tools. The new session can recall the hiring target but has its own summary. |
| [Track a Project](03_team_entity_memory.py) | The project manager and technical lead review Atlas. Compare the saved project facts before and after the scope change. Check whether the team remembers the project lead. |
| [Track a Release Plan](04_team_session_planning.py) | All three turns reuse one session ID. Compare the saved plan and progress after each update. The example tracks a fictional rollout and performs no deployment. |
| [Keep a Decision Log](06_team_decision_log.py) | The board recommends a database and then a cache. Each `log_decision` call records reasons and alternatives. The final printout shows recent decisions from this isolated database across both sessions. |
| [Remember a Preferred Name](07_team_user_profile.py) | The profile store can keep a full name and a preferred name separately. Check for Marc in the second greeting. Change the preferred name to see what the team saves. |
| [Recall a Business Constraint](08_team_user_memory.py) | The strategy team learns the founder's situation in one session. Check whether the follow-up advice addresses acquisition costs without repeating that constraint in the question. |
| [Save Milestones with a Tool](10_team_agentic_learning.py) | The profile updates automatically. The team chooses when to call `update_user_memory` for the dates. Check for the tool name and compare the saved milestones with the timeline. |

## Save operating practices

[Save operating practices](05_team_learned_knowledge.py) uses in-memory sessions and a temporary LanceDB index. OpenAI embedding requests can incur additional charges. The script removes its index on exit.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow
.venvs/demo/bin/python cookbook/03_teams/12_learning/05_team_learned_knowledge.py
```

The launch review should reflect two earlier lessons, one about PgBouncer and another about resource limits. Try omitting one lesson.

## Learn with asynchronous PostgreSQL

[Learn with async PostgreSQL](09_team_async_learning.py) requires a disposable PostgreSQL database. Set `COOKBOOK_DB_URL` privately to its SQLAlchemy connection URL using `postgresql+psycopg://`. The example writes sessions and learning records, which remain in the database. Each run uses a fresh reader ID to avoid reusing earlier data.

```bash
uv pip install --python .venvs/demo/bin/python openai sqlalchemy "psycopg[binary]"
.venvs/demo/bin/python cookbook/03_teams/12_learning/09_team_async_learning.py
```

The team awaits each run and reads the saved profile and preferences with `arecall`. The second question uses a new session for the same reader. Look for a systems explanation that reflects the reader's background.
