# A2A

Discover an agent by reading its card, then send messages and reuse the context ID to keep the conversation going. The same protocol works with a team, an external coding agent and a trip planner that calls two specialists.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Expose one persistent Agent with `a2a_interface=True`. |
| `client.py` | Send, stream, preserve multi-turn context, and handle an unavailable server with `A2AClient`. |
| `agent_card.py` | Read stable Agent card identity and endpoint fields with the sync and async client APIs. |
| `team.py` | Expose, discover, and call a Team under `/a2a/teams`. |
| `external_agent.py` | Expose, discover, and call an external Codex Agent under `/a2a/agents`. |
| `multi_agent/weather_agent.py` | Serve the OpenWeather-backed specialist on port 7782. |
| `multi_agent/airbnb_agent.py` | Serve the OpenBNB MCP-backed specialist on port 7783. |
| `multi_agent/trip_planning_a2a_client.py` | Use async A2A client tools to orchestrate both specialists, then expose the planner on port 7779. |

## Discover an agent without a model key

Activate a virtual environment in each terminal at the repository root. Use the A2A extra to install a2a-sdk 1.x. An older environment with 0.3.x cannot start this server.

```bash
uv pip install -e 'libs/agno[a2a,os,sqlite]' openai
python cookbook/05_agent_os/15_a2a/basic.py
```

In a second terminal, compare the sync and async results. Both should identify `A2A Assistant` at `http://127.0.0.1:7779/a2a/agents/a2a-assistant`.

```bash
python cookbook/05_agent_os/15_a2a/agent_card.py
```

## Start a conversation

Stop the server with Ctrl+C, set `OPENAI_API_KEY` in its terminal and restart `basic.py`. In the second terminal, run the client. It sends three messages that can incur charges.

```bash
python cookbook/05_agent_os/15_a2a/client.py --code maple-17
```

Look for `maple-17` in the follow-up and watch the last answer stream. Stop the server and try again to see the unavailable-server message. The server stores conversations in `tmp/a2a_basic.db`. Use fictional data and keep these unauthenticated examples on loopback.

## Routes and discovery

`a2a_interface=True` exposes all Agents, Teams, and Workflows registered with
that AgentOS. Use an explicit interface such as
`interfaces=[A2A(agents=[public_agent])]` when only selected entities should be
served or the interface needs custom tags.

The explicit interface also takes the settings an Agent card carries:

| Setting | What it does |
|---|---|
| `base_url` | Public URL the cards advertise. Set it behind a proxy; it defaults to the URL the request came in on. |
| `security_schemes` | How a client must authenticate. AgentOS fills it in when it requires a token. |
| `provider` | Organization serving the entities. |
| `documentation_url`, `icon_url` | Links the cards carry. |
| `enable_v0_3_compat` | Also serve A2A v0.3 clients on the same endpoint. On by default. |

With authorization enabled, reading a card or a task requires the `read`
scope and sending a message or cancelling a task requires the `run` scope.
Both the global scope (for example `agents:read`) and a per-agent scope such
as `agents:{id}:read` are accepted, under any prefix.

Each Agent is served on two routes:

| Operation | Route |
|---|---|
| Discover | `GET /a2a/agents/{id}/.well-known/agent-card.json` |
| A2A endpoint | `POST /a2a/agents/{id}` |

The A2A endpoint speaks JSON-RPC. The method in the request body selects the
operation:

| Operation | A2A v1.0 method | A2A v0.3 method |
|---|---|---|
| Send | `SendMessage` | `message/send` |
| Stream | `SendStreamingMessage` | `message/stream` |
| Get task | `GetTask` | `tasks/get` |
| List tasks | `ListTasks` | none |
| Cancel task | `CancelTask` | `tasks/cancel` |

A2A v1.0 methods must carry the `A2A-Version: 1.0` header. A2A v0.3 methods
need no header, so standard A2A v0.3 clients (for example ones built on
`a2a-sdk` 0.3) keep working. The Agent card lists both versions under
`supportedInterfaces`.

For the first-party client, pass the entity root as `base_url`, for example:

```python
client = A2AClient(
    "http://127.0.0.1:7779/a2a/agents/a2a-assistant"
)
```

`send_message()` and `stream_message()` are asynchronous. A completed
`TaskResult` already exposes the response as `.content`; no manual JSON-RPC
unwrapping is needed. Pass a returned `.context_id` to the next call to keep
the same AgentOS session. Card discovery has both a synchronous
`get_agent_card()` method and an asynchronous `aget_agent_card()` method.
The client sends every request to its `base_url`, whatever URL the Agent card
advertises.

## Serve and call a Team

Stop `basic.py` to free port 7779. Start the team with `OPENAI_API_KEY` set.

```bash
python cookbook/05_agent_os/15_a2a/team.py
```

In another terminal:

```bash
python cookbook/05_agent_os/15_a2a/team.py --demo
```

Teams use the same protocol shape under their own namespace:

- `GET /a2a/teams/{id}/.well-known/agent-card.json`
- `POST /a2a/teams/{id}`

## Serve and call an external Agent

Stop `team.py`. Install the Codex CLI and the `openai-codex` Python package. Run the server from a project you are comfortable letting Codex read. The agent uses the current directory in read-only mode. Running the demo can incur charges.

```bash
python cookbook/05_agent_os/15_a2a/external_agent.py
```

In another terminal:

```bash
python cookbook/05_agent_os/15_a2a/external_agent.py --demo
```

External agents such as `CodexAgent` and `ClaudeAgent` are served on the same
routes as native Agents. The AgentOS database stores each run before it
starts, so the demo reads the finished task back with `aget_task`.

## Run the multi-agent topology

Stop the previous server on port 7779. Set `OPENAI_API_KEY` for each server.
Install the MCP extra and the weather dependency in the same environment.

```bash
uv pip install -e 'libs/agno[mcp]' requests
```

The Airbnb specialist uses Node.js and `npx` to run the third-party package
`@openbnb/mcp-server-airbnb`. Review it before starting the server. Its default
access rules can prevent a search.

The weather server needs `requests` and an OpenWeather key for geocoding and
current conditions. It reports Celsius, so check the city and country when
several places share a name. A lookup can use two service calls. Avoid HTTP
debug logging because OpenWeather puts the key in the URL. Model and service
calls can incur charges. The SQLite file `tmp/a2a_weather.db` persists locally.

Start the services in this order, one terminal per command:

```bash
export OPENWEATHER_API_KEY=...
python cookbook/05_agent_os/15_a2a/multi_agent/weather_agent.py
```

```bash
python cookbook/05_agent_os/15_a2a/multi_agent/airbnb_agent.py
```

```bash
python cookbook/05_agent_os/15_a2a/multi_agent/trip_planning_a2a_client.py
```

The topology is:

| Service | Port | Entity root |
|---|---:|---|
| Trip planner | 7779 | `/a2a/agents/trip-planner` |
| Weather specialist | 7782 | `/a2a/agents/weather-agent` |
| Airbnb specialist | 7783 | `/a2a/agents/airbnb-agent` |

With all three servers running, call the planner from a fourth terminal:

```bash
python cookbook/05_agent_os/15_a2a/multi_agent/trip_planning_a2a_client.py --demo
```

The demo requests a two-night stay starting seven days from today. It asks for current weather and lodging suggestions.
The planner's two async tools use `A2AClient`, check the downstream task
status, and consume `TaskResult.content`. The weather and Airbnb Agents remain
independently discoverable and callable.

## How tasks run

- An Agent, Team or external Agent with a database runs every message in the
  background, so any replica can read its task. A message sent without waiting
  for the result returns the task as `submitted` with status 200.
- Background runs share one limit per process,
  `AGNO_BACKGROUND_MAX_CONCURRENCY` (32 by default). A message over the limit
  waits as `submitted`.
- A run interrupted by a crash stays `working`.
- Subscribing to a task works on the replica running it. So does cancelling
  it, unless the replicas share a cancellation manager.
- A Workflow, or an entity without a database, runs in the server process. A
  run still going when the server restarts is lost.
- A paused run can be continued only when the entity has a database. Without
  one, a continue ends the task `failed`.
- `ListTasks` lists the newest 1000 tasks of an entity, and its `totalSize`
  stops at 1000. Read an older task by its ID with `GetTask`.

## Migrating from the A2A v0.3 interface

The `/v1/message:send`, `/v1/message:stream`, `/v1/tasks:get` and
`/v1/tasks:cancel` routes are gone. Every operation is a JSON-RPC request to
the entity's one A2A endpoint. Upgrade the server and `A2AClient` together: an
`A2AClient` from an earlier Agno release calls the removed routes, and this
`A2AClient` does not talk to an earlier Agno A2A server. The `a2a` extra now
requires `a2a-sdk>=1.2.2,<2`.

```python
# Before: one route per operation, such as
# POST http://127.0.0.1:7779/a2a/agents/a2a-assistant/v1/message:send
# Now: every operation goes to the entity root.
AGENT_URL = "http://127.0.0.1:7779/a2a/agents/a2a-assistant"
client = A2AClient(AGENT_URL)

# AgentCard.capabilities is a dict instead of a list.
card = client.get_agent_card()
streaming = card.capabilities.get("streaming")

# The protocol is negotiated from the Agent card; drop protocol= and a2a_protocol=.
remote = RemoteAgent(base_url=AGENT_URL, agent_id="a2a-assistant", protocol="a2a")
```

An unknown task is reported as a JSON-RPC error (`TaskNotFound`) instead of an
HTTP 404. `A2AClient(protocol=...)` and `RemoteAgent(a2a_protocol=...)` are
deprecated and emit a warning.

## Choosing an A2A entry point

- Use `a2a_interface=True` or `A2A(...)` in this lesson to **serve** a local
  AgentOS entity over A2A.
- Use `A2AClient` in this lesson for direct protocol calls, task metadata,
  streaming events, and explicit context threading.
- Use `RemoteAgent(protocol="a2a")` in `20_remote` when a remote A2A entity
  should behave like a composable Agent inside another Agent or Team.
