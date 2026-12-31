# Remote components

Run the native examples first. One local AgentOS hosts two agents, a team and
a workflow. The client sends a request to a component by ID and gets back a
complete result or a stream. The server holds the model key and persists runs.

## Discover an agent without a model key

Activate a virtual environment in each terminal at the repository root.
Use a trusted machine and leave `OS_SECURITY_KEY` unset for this first run.
The server listens on loopback and stores runs in `tmp/remote_agentos.db`.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai
python cookbook/05_agent_os/20_remote/servers/agentos_server.py
```

In the second terminal, read the agent configuration.

```bash
python cookbook/05_agent_os/20_remote/remote_agent.py --describe
```

Look for `Remote Assistant`, its ID `assistant-agent` and its description.
The client exits before starting a run.

## Run the calculator and follow up

Stop the server with Ctrl+C, set `OPENAI_API_KEY` in its terminal and restart
`servers/agentos_server.py`. Anyone with access to the unsecured port can use
the server’s key. Use sample data. The following clients can incur charges.

```bash
python cookbook/05_agent_os/20_remote/remote_agent.py
python cookbook/05_agent_os/20_remote/remote_team_and_workflow.py
python cookbook/05_agent_os/20_remote/remote_team.py
python cookbook/05_agent_os/20_remote/remote_workflow.py
```

| Client | What to look for |
|---|---|
| [remote_agent.py](remote_agent.py) | The first answer should be 391. The streamed follow-up should be 392. Both use one user and session. |
| [remote_team_and_workflow.py](remote_team_and_workflow.py) | One user gets a team comparison and a workflow calculation, each with its own session and run IDs. |
| [remote_team.py](remote_team.py) | The coordinator delegates to a researcher. Filter by team event classes to print the coordinated answer once. |
| [remote_workflow.py](remote_workflow.py) | Send structured sales figures, then stream a profit calculation. Wait for workflow completion even after the agent step returns text. |

Each native client creates a new sample user per invocation. A user ID
groups records. A session ID groups turns. A run ID identifies one execution.
These IDs do not authenticate the caller. The wrappers are asynchronous.
Await a complete run, check `raise_for_status()`, or iterate `arun(..., stream=True)`
directly and handle errors and early disconnects.

## Try the native gateway

Keep the unsecured server running. In a second terminal with its own
`OPENAI_API_KEY` for the gateway’s local agent, start [native_gateway.py](native_gateway.py).

```bash
python cookbook/05_agent_os/20_remote/native_gateway.py
```

Once port 7777 is ready, run the same assistant client in a third terminal.

```bash
python cookbook/05_agent_os/20_remote/remote_agent.py --gateway
```

The gateway serves `gateway-agent` locally with `tmp/native_gateway.db`.
Calls for the other four IDs still run on port 7780. Check both server logs
to see the forwarding. Stop the gateway before switching servers or trying
the multi-protocol gateway below.

## Authenticate discovery and execution

Stop the unsecured server. Set the same private development key in
`OS_SECURITY_KEY` in both terminals. Keep `OPENAI_API_KEY` on the server.
Restart the [server](servers/agentos_server.py) in the first terminal.

```bash
python cookbook/05_agent_os/20_remote/servers/agentos_server.py
```

In the second terminal, [remote_auth.py](remote_auth.py) authenticates
discovery using a bearer header on `AgentOSClient` and supplies `auth_token`
to a separate `RemoteAgent.arun` call. The team and workflow clients do both
when started with `--auth`. Pass the raw key to `auth_token` on every call.

```bash
python cookbook/05_agent_os/20_remote/remote_auth.py
python cookbook/05_agent_os/20_remote/remote_team.py --auth
python cookbook/05_agent_os/20_remote/remote_workflow.py --auth
```

A shared key protects the demo service. For deployments use HTTPS and enforce
caller-specific authorization. Stop the secured server and unset
`OS_SECURITY_KEY` in the demo terminals before continuing.

## Try the same components over A2A

Agno's A2A server needs `a2a-sdk[http-server]>=1.2.2,<2`. If your demo
environment has 0.3.x, create a separate environment for these commands.

```bash
uv venv .venvs/remote
uv pip install --python .venvs/remote/bin/python -e "libs/agno[os,a2a]" openai sqlalchemy
.venvs/remote/bin/python cookbook/05_agent_os/20_remote/servers/agentos_server.py --a2a
```

In another terminal run [a2a_components.py](a2a_components.py).

```bash
.venvs/remote/bin/python cookbook/05_agent_os/20_remote/a2a_components.py
```

Each wrapper uses its full entity URL for Agent Card discovery and messaging.
The same backend also keeps its native AgentOS routes. Stop the A2A-enabled
server before starting another process on port 7780.

## Combine Agno and Google ADK peers

Use an environment with A2A 1.x for the Agno processes below. If needed,
activate `.venvs/remote` in each Agno terminal.
Set `GOOGLE_API_KEY` in the ADK terminal. Use `OPENAI_API_KEY` in the Agno
server, hybrid team and gateway terminals. Keep Google ADK and its dependencies
in a separate environment.

| Process | Port | Entities |
|---|---:|---|
| `servers/agentos_server.py` | 7780 | `assistant-agent`, `researcher-agent`, `research-team`, `qa-workflow` |
| `servers/a2a_server.py` | 7781 | `a2a-assistant` |
| `servers/adk_server.py` | 8001 | `facts_agent` |
| `gateway.py` | 7777 | `gateway-agent` plus all remote entities |

Start the three upstream servers in this order, one terminal per command:

```bash
python cookbook/05_agent_os/20_remote/servers/agentos_server.py
```

```bash
python cookbook/05_agent_os/20_remote/servers/a2a_server.py
```

```bash
uv run --isolated \
  --with "google-adk>=2.5" \
  --with "a2a-sdk[http-server]>=1.2.2,<2" \
  --with uvicorn \
  cookbook/05_agent_os/20_remote/servers/adk_server.py
```

The ADK server imports Google ADK and builds its agent card when Uvicorn calls
`app()`. Use the isolated command above to keep its dependencies separate.

Wait for the AgentOS health routes and the Google ADK agent card before
starting the gateway. Its `create_agent_os()` factory reads remote configuration
and Agent cards. Check each upstream from a separate terminal.

```bash
curl -fsS http://127.0.0.1:7780/health
curl -fsS http://127.0.0.1:7781/a2a/agents/a2a-assistant/.well-known/agent-card.json
curl -fsS http://127.0.0.1:8001/.well-known/agent-card.json
```

Run these clients when their dependencies are ready. Each run uses fresh conversations. The first compares two
A2A peers on 7781 and 8001. The second delegates to the native and Agno A2A
agents on 7780 and 7781.

```bash
python cookbook/05_agent_os/20_remote/remote_via_a2a.py
python cookbook/05_agent_os/20_remote/remote_as_team_member.py
```

### Run the multi-protocol gateway

After all three upstreams are ready:

```bash
python cookbook/05_agent_os/20_remote/gateway.py
```

The gateway exposes one normal AgentOS API at `http://127.0.0.1:7777`. Its
`/config` response contains the local `gateway-agent`, three remote Agents,
the remote Team, and the remote Workflow. Runs sent to those entity IDs are
forwarded through their configured transports.

## Choose the right client

- Use `RemoteAgent`, `RemoteTeam`, or `RemoteWorkflow` with the default
  `protocol="agentos"` when the peer is AgentOS and native run, session, and
  configuration semantics matter. Pass the server root plus the entity ID.
- Use `RemoteAgent(protocol="a2a")` when an A2A entity should behave like a
  composable Agno Agent. For an Agno peer, pass the full entity root. For
  Google ADK, pass the server root. The protocol version is negotiated from the
  peer's Agent card.
- Use the lower-level `A2AClient` from `15_a2a` when the application needs
  protocol task IDs, context IDs, Agent cards, or raw A2A stream events.

`get_agent_config()` on an A2A RemoteAgent returns a small AgentOS-compatible
view derived from its Agent card, read from `/.well-known/agent-card.json`
under the configured `base_url`. `remote_via_a2a.py` demonstrates
card-derived introspection and runs for both peers. The hybrid team prints each member’s response followed by the combined answer.

## Current remote boundaries

Basic remote calls and HTTP streaming are supported. AgentOS gateway routes do
not make every local lifecycle feature transparent: background execution,
run polling and listing, checkpoints, resumable streams, and remote Workflow
continuation over WebSocket are not supported. A2A remote components also do
not support AgentOS continuation or cancellation semantics.

Google ADK's A2A adapter is experimental and emits corresponding warnings at
startup. The isolated command keeps those dependencies and warnings scoped to
the ADK server.
