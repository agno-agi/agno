# AgentOS component checks

## 28 December 2026 · SQLite component round trips

**PASS** In both environments each get script reported the missing save first. The agent, team and workflow then loaded after saves of versions 1 and 2. The registry restored eight notebooks, discovered the weather tool and listed explicit tools over HTTP. Claude and Codex configurations reloaded without starting either SDK. No PostgreSQL, sandbox or live model runs.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### user_isolation_os.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/34_components/user_isolation_os.py` from the repository root.

**Result:** Startup failed without a JWT verification key. With a temporary key, anonymous access to /components returned 401. No signed user operations in this check.

---

## 2026-12-24

From the repository root, use `.venvs/demo/bin/python cookbook/05_agent_os/34_components/<file>` with the filenames below. For the offline checks the demo interpreter ran each file in a disposable directory with the local framework on the import path, telemetry off, network connections blocked and no provider credentials. Every script imported without creating a database file or starting a server. Each non-server script ran twice. The servers used in-process HTTP requests.

| File | Offline status | Observed result |
| --- | --- | --- |
| `save_agent.py` | PASS | Saved versions 1 and 2 under the same ID |
| `get_agent.py` | PASS | Loaded `agno-agent` with the Terra model |
| `save_team.py` | PASS | Saved versions 1 and 2 of the content team |
| `get_team.py` | PASS | Restored both member agents and their models |
| `save_workflow.py` | PASS | Saved versions 1 and 2 of the release-note workflow |
| `get_workflow.py` | PASS | Restored two steps with their agents and models |
| `registry.py` | PASS | Called the restored tool and produced a typed result for eight notebooks |
| `external_agents.py` | PASS | Restored the Claude and Codex adapter classes, with read-only mode on Codex |
| `auto_populate_registry.py` | PASS | Printed two distinct models, one tool and the database, with no duplicate Terra entry |
| `auto_populate_registry_os.py` | PASS | `GET /registry` returned 200 with the team, models, database and weather tool |
| `agent_os_registry.py` | PASS | `GET /registry` returned 200 with the agent, four models and three tools |
| `demo.py` | PASS | `GET /registry` returned 200 with PgVector, a custom function and both schemas. No database connection was exercised |
| `user_isolation_os.py` | PASS | Anonymous listing returned 401. Alice created a draft and a published agent. Bob saw 404 and 200 respectively. His attempted update returned 403 |

All three load scripts also reported the matching save command on a fresh database. See the [workflow results](workflows/TEST_LOG.md) for the nine nested files.

The checks did not run model requests, external coding tools, a container, the optional PostgreSQL sandbox save, live PgVector access, Parallel or a listening server. The earlier PostgreSQL examples used a different schema and access rules.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/05_agent_os/34_components --recursive
ruff check cookbook/05_agent_os/34_components
ruff check --select I cookbook/05_agent_os/34_components
ruff format --check cookbook/05_agent_os/34_components
```

All four checks passed on 22 files.

### Disposable PostgreSQL follow-up on 24 December 2026

**Status** PASS

**Description** Used `COMPONENTS_DB_URL` with a temporary PostgreSQL 18
database. Ran `external_agents.py --sandbox` twice, then started `demo.py`
through its application lifespan and read the registry.

**Result** Both saves restored the sandbox reference `docker-local`. The
registry returned 200 with the database, function and both custom schemas.
No coding agent, sandbox execution, embedding or model request ran.
