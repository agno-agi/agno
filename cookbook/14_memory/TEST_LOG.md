# User memory checks

## 28 December 2026 · Offline checks

**Status:** PASS with fixtures

**Description:** Exercised all 22 scripts with isolated local stores or provider fixtures and blocked network access. Agent calls received scripted replies. The quickstart and chronological search ran with the OpenAI package blocked.

**Result:** Verified targeted edits, retrieval across database adapters, separate contexts in concurrent requests and provider write controls. The tokenizer cache was empty, so the optimization checks used Agno's built-in estimate. No external model, hosted database, search or provider behavior was verified.

- [00_quickstart](00_quickstart/TEST_LOG.md)
- [01_agents](01_agents/TEST_LOG.md)
- [02_shared_memory](02_shared_memory/TEST_LOG.md)
- [03_memory_manager](03_memory_manager/TEST_LOG.md)
- [04_optimization](04_optimization/TEST_LOG.md)
- [05_integrations](05_integrations/TEST_LOG.md)

## 2026-12-24 · Context, reruns and storage

**PASS offline** with the development and demo interpreters. The checks ran the named scripts from isolated working directories. The OpenAI SDK received synthetic HTTP responses, and the search tool received a local article. No live provider credentials, model calls or public searches were used. These checks verify which facts reach each request. A model's choice to save, correct or forget a fact can vary.

| File | Observed result |
| --- | --- |
| `automatic_memory.py` | With and without `--without-context`, the manager replaced hiking with soccer. Only the default included the saved hobby in the second session's agent request. |
| `agentic_memory.py` | The agent called the manager for add, change and delete. Painting became drawing and the final list was empty. |
| `research_preferences.py` | The researcher's request included the interviewer's saved interest. The web tool returned the local article. |
| `sports_preferences.py` | Both manager prompts included the name-omission instruction. The fixture updated the preference. No automatic privacy guarantee was tested. |
| `user_profiles.py` | Three weekend requests each included only the matching user's preference. |
| `concurrent_profiles.py` | All three concurrent profiles stayed separate. Injected HTTP errors at the introduction and at the follow-up both surfaced as run failures. |
| `shared_trip_plan.py` | The editor and returning planner received the saved hiking preference and distinct prior response IDs. |
| `travel_tools.py` | The agent saved and fetched the Cape Town plan through explicit tools. The delete tool was absent. |
| `reopen_profile.py` | Each backend read its saved fact through a fresh adapter. An unrelated user could not retrieve it. With `--ask`, the agent received the preference. Missing service URLs stopped the script. |

All nine scripts imported silently without creating files. The seven file-backed chat examples retained earlier user and memory IDs on rerun. The storage example used temporary SQLite, disposable local PostgreSQL 18 and MongoDB 8 instances, and the real Redis adapter with `fakeredis`. The development environment used a cached PyMongo package. A Redis server, restart durability and live model behavior remain unverified.

To repeat the local storage check from the repository root, run the command twice and compare the generated profile IDs.

```bash
.venvs/demo/bin/python cookbook/14_memory/00_quickstart/reopen_profile.py
```

## 2026-12-24 · Initial migration

Run from the repository root with `.venvs/demo/bin/python cookbook/14_memory/<section>/<file>`. The offline checks used the demo interpreter, temporary state, blocked network connections and local response fixtures. The fixture supplied synthetic facts to the manager's add tool. The database, context assembly, agent runs and session handling used the real framework. A fixture pass does not verify model judgment, corrections or search results.

| File | Offline status | Observed result |
| --- | --- | --- |
| `automatic_memory.py` | PASS with fixture | Three turns completed across two sessions with one profile |
| `agentic_memory.py` | PASS with fixture | The agent's update tool reached the manager, which exposed add, update and individual delete |
| `research_preferences.py` | PASS with fixture | The researcher's model input included the interviewer's saved preference |
| `sports_preferences.py` | PASS with fixture | Both turns wrote sample records through the configured manager. Name omission needs a live check |
| `user_profiles.py` | PASS with fixture | Three user profiles had two records each. Each follow-up contained only that profile's interests |
| `concurrent_profiles.py` | PASS with fixture | Concurrent runs retained three distinct profiles and separate follow-up contexts |
| `shared_trip_plan.py` | PASS with fixture | Both later turns included the prior answer and stored fact |
| `travel_tools.py` | PASS with fixture | Both turns completed. The model received memory and web search tools with deletion disabled |

All 21 active examples imported without creating a database file or opening a network connection. The recursive pattern check, Ruff, import sort and format checks passed. No live providers or search services were used.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/14_memory --recursive
ruff check cookbook/14_memory
ruff check --select I cookbook/14_memory
ruff format --check cookbook/14_memory
```

See [manager](03_memory_manager/TEST_LOG.md), [optimization](04_optimization/TEST_LOG.md) and [provider](05_integrations/TEST_LOG.md) results.
