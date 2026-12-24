# Save and restore AgentOS components

Save an agent to SQLite, then load it in a fresh Python process. A second save gives the same agent a new version. Teams keep references to their members and workflows keep references to their steps.

## Try it locally

Use the [demo environment](../../../scripts/demo_setup.sh) from the repository root. The commands below write to `tmp/components.db` and need no provider keys. Keep the same working directory for the save and the load.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/34_components/save_agent.py
.venvs/demo/bin/python cookbook/05_agent_os/34_components/get_agent.py
```

Look for `Saved agent as version 1` on a fresh database and `Loaded Agno Agent (agno-agent)`. Change the name in [save_agent.py](save_agent.py), keep the ID and rerun both commands. To compare versions, add `version=1` to the lookup in [get_agent.py](get_agent.py).

| To save | Then load | What to look for |
| --- | --- | --- |
| [save_team.py](save_team.py) | [get_team.py](get_team.py) | A researcher and writer working together |
| [save_workflow.py](save_workflow.py) | [get_workflow.py](get_workflow.py) | Two steps that turn a release note into a post |

For an actual response, set `OPENAI_API_KEY` and add `--run` to a `get_*.py` command. This sends the sample prompt to OpenAI and can incur charges. The saved components persist between runs. Use `get_agents`, `get_teams` or `get_workflows` with the same database to list them.

## Restore code with a registry

A database can store a function's name. A registry supplies the callable when you load the component. These examples use separate local files under `tmp/`.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/34_components/registry.py
.venvs/demo/bin/python cookbook/05_agent_os/34_components/auto_populate_registry.py
.venvs/demo/bin/python cookbook/05_agent_os/34_components/external_agents.py
```

- [registry.py](registry.py) restores a tool and a Pydantic schema. The tool finds eight notebooks and the schema formats the result.
- [auto_populate_registry.py](auto_populate_registry.py) shows the two distinct models, a sample weather tool and a database discovered from a team and workflow. The shared model appears once.
- [external_agents.py](external_agents.py) restores Claude and Codex configurations without starting either coding agent. The demo uses the Claude and Codex SDKs. With the local [PostgreSQL setup](../../scripts/run_pgvector.sh), add `--sandbox` to store and resolve a Docker sandbox by ID in PostgreSQL. This does not start a container. Keep host execution disabled for stored configurations unless you have reviewed their permission settings, working directories and tools.
- [Workflow components](workflows/README.md) cover custom functions, branches, parallel research, loops and human review.

## Inspect a running registry

Start one local server at a time. Keep the default localhost binding. The registry examples are intended for development and have no user authorization configured. Open [the registry](http://localhost:7777/registry), then stop the server with Ctrl+C.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/34_components/auto_populate_registry_os.py
```

Try [filtering for tools](http://localhost:7777/registry?resource_type=tool) to find `get_weather`. Switch to [agent_os_registry.py](agent_os_registry.py) to inspect explicit tools and models from several providers. Listing entries requires no model calls. Running the registered Claude agent uses `ANTHROPIC_API_KEY` and can incur charges.

[demo.py](demo.py) adds schemas, functions and a PgVector database. Start the [local PostgreSQL service](../../scripts/run_pgvector.sh) first. This example registers Parallel tools only when `PARALLEL_API_KEY` is set. Use a dedicated development instance. Both this server and the optional `external_agents.py --sandbox` step read `COMPONENTS_DB_URL`, defaulting to local PostgreSQL on port 5532.

## Compare draft and published access

[user_isolation_os.py](user_isolation_os.py) uses a separate SQLite database and requires a JWT signing key. In a fresh shell, generate a temporary key for this server only.

```bash
export JWT_VERIFICATION_KEY="$(.venvs/demo/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venvs/demo/bin/python cookbook/05_agent_os/34_components/user_isolation_os.py
```

An anonymous request to [the components endpoint](http://localhost:7777/components) should return 401. For a two-user check, use locally signed HS256 tokens with different `sub` values and `components:read` and `components:write` scopes. Create an agent as Alice through `POST /components`. Compare `GET /components/{component_id}` as Bob for a draft and a published component.

Bob gets 404 for Alice's draft. Publishing gives Bob read access, while an attempted update still returns 403. Administrators can manage all components. Code-defined agents are shared. Stop the server and close the shell to discard the temporary key. The records stay in `tmp/user_isolation_os.db`.
