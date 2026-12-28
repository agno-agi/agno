# MCP

Use AgentOS to publish tools, agents, teams and workflows at `/mcp`.
To connect an agent to an existing MCP server, see [MCP tools](../../91_tools/mcp/).

## Look up a book in memory

From the repository root, activate your virtual environment in each terminal.
[Find a book](shared_tool_result.py) through an in-memory MCP client. The agent and team share the tool definition. The client calls it directly, so you need no model key or running server.

```bash
uv pip install -e 'libs/agno[os,mcp]' httpx
python cookbook/05_agent_os/14_mcp/shared_tool_result.py
```

Look for World Atlas on shelf 4 in both the text and the structured result. The second lookup asks for Almanac, which is missing. The tool returns an error the caller can handle.

## Inspect an order tool over HTTP

[Inspect tools](inspect_tools.py) serves one local function with two sample orders. It needs the MCP dependencies. No model key or order service is needed.

```bash
python cookbook/05_agent_os/14_mcp/inspect_tools.py
```

In a second terminal, leave `AGENTOS_URL` unset. Get the input schema from the server card and run the tool over HTTP.

```bash
python cookbook/05_agent_os/14_mcp/inspect_tools.py --client
python cookbook/05_agent_os/14_mcp/inspect_tools.py --client --order A102
```

Look for the required `order_id`, then compare “Out for delivery” with “Arrives Friday”. Try an unknown order. Stop the server with Ctrl+C.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Serve the eight default AgentOS MCP tools. |
| `agents_as_tools.py` | Expose agents directly as named MCP tools. |
| `mcp_client.py` | Discover, pause, continue, cancel, and inspect runs with a protocol-level client. |
| `inspect_tools.py` | List and run published tools over plain HTTP, the way MCP Inspector does. |
| `custom_tools.py` | Expose one purpose-built tool. |
| `shared_tool_result.py` | Share a typed tool across an Agent, a Team and MCP without a model call. |
| `server_identity.py` | Set the name, version and instructions the server reports to connecting clients. |
| `toolkit_tools.py` | Serve a whole toolkit, flattened into one MCP tool per method. |
| `secure_mcp.py` | Mint a PAT, authorize its principal, restrict hosts and tool tags, and return full results. |
| `stateless.py` | Serve `/mcp` with no session between requests, so any replica can answer any request. |
| `elicitation.py` + `elicitation_client.py` | Ask the MCP client's user to confirm a tool call or a step, or supply input, when an agent's, team's or workflow's run pauses. |
| `tasks.py` + `tasks_client.py` | Run an agent, team or workflow as an MCP task: get a task id at once, poll it, answer its question, or cancel it. |
| `tasks_durable.py` + `tasks_client.py` | The same, with tasks on a durable queue (Postgres): any worker claims the run, and it survives a restart. |
| `oauth_builtin.py` | Run AgentOS's database-backed OAuth authorization server. |
| `oauth_agno.py` | Run the same server with sign-in on os.agno.com instead of a connect secret. |
| `oauth_authkit.py` | Use WorkOS AuthKit as an external authorization server. |

## Run a local server

For the agent examples, install the additional packages and set `OPENAI_API_KEY` on the server. Requests to the model can incur charges.

```bash
uv pip install -e 'libs/agno[os,mcp,openai]'
python cookbook/05_agent_os/14_mcp/custom_tools.py
```

Leave the server running and open `http://127.0.0.1:7777/mcp/server-card`. Look for `ask_workspace`. From another terminal, try the sample question.

```bash
curl -sS -H 'Content-Type: application/json' \
  -d '{"arguments":{"question":"Where can I find a quiet room?"}}' \
  http://127.0.0.1:7777/mcp/server/tools/ask_workspace/run
```

Look for floor two in the answer. Stop the server with Ctrl+C before trying the next example. Use a trusted local computer and fictional data. Model inputs may include tool results. The open examples bind to loopback and share local data. SQLite files under `tmp/` can contain prompts and responses. The OAuth files can also contain sensitive credentials.

The tool, identity, stateless, elicitation, task and OAuth servers below build their applications in `create_app()`. Run their files directly or use an ASGI factory, for example `uvicorn custom_tools:create_app --factory --app-dir cookbook/05_agent_os/14_mcp --host 127.0.0.1 --port 7777`.

The examples use `mcp=` and `MCPConfig`. The deprecated names `mcp_server=`, `MCPServerConfig` and `enable_builtin_tools` remain aliases.

## Default MCP tools

Connect an MCP client to `http://127.0.0.1:7777/mcp` for the local examples. Configure `MCPConfig.server_card_url` to advertise a different endpoint on the server card.

Plain `mcp=True` exposes eight tools:

| Tag | Tools |
|---|---|
| `core` | `get_agentos_config`, `run_agent`, `run_team`, `run_workflow`, `continue_run`, `cancel_run` |
| `session` | `get_sessions`, `get_session_runs` |
| `lifecycle` | `continue_run`, `cancel_run` (also tagged `core`) -- opt in alongside exposed components with `lifecycle_tools=True`; use `default_tools=True, include_tags={"lifecycle"}` to serve just the pair |

Set `OPENAI_API_KEY` on the server. The client uses FastMCP and defaults to
`http://127.0.0.1:7777/mcp`. Leave `AGENTOS_MCP_URL` unset for this example.
Each run can incur model charges. The server stores sessions in `tmp/mcp_basic.db`.

Run the server and client in separate terminals:

```bash
python cookbook/05_agent_os/14_mcp/basic.py
python cookbook/05_agent_os/14_mcp/mcp_client.py
```

The client lists tools and agents, then requests a simulated billing restart.
Watch for `PAUSED`. It approves only that tool and service, prints the result
and reads the saved run back. No service is restarted.

Try a fresh run and request cancellation at the pause. The acknowledgement
means the server received the request. Stop the server with Ctrl+C.

```bash
python cookbook/05_agent_os/14_mcp/mcp_client.py --cancel
```

Run tools return a trimmed result by default: answer content plus
`run_id`, `session_id`, `status`, and unresolved requirements when paused.

## Choose the published tools

Both `default_tools` and `lifecycle_tools` now default to `False` in `MCPConfig`.
A custom tool list publishes exactly those tools. `mcp=True` still enables all
eight default tools, including `continue_run` and `cancel_run`.

```python
# Publish only your product agent.
mcp = MCPConfig(tools=[product_agent.as_tool(name="ask_product_agent")])

# Add continuation and cancellation for exposed components that need them.
mcp = MCPConfig(tools=[approval_agent.as_tool(name="ask_approval_agent")], lifecycle_tools=True)

# Add all eight default tools, including continuation and cancellation.
mcp = MCPConfig(tools=[product_agent.as_tool(name="ask_product_agent")], default_tools=True)

# Customize the default interface: explicitly opt in.
mcp = MCPConfig(default_tools=True, name="Support", stateless=True)
```

`lifecycle_tools=True` is an additive opt-in for exposed agents, teams, and
workflows. `lifecycle_tools=False` does not remove tools enabled by
`default_tools=True`. For example, `default_tools=True, include_tags={"session"}`
serves only the two session tools; `exclude_tags={"core"}` also removes the run
and lifecycle tools unless lifecycle tools are separately enabled. Because the
pair also carries the `core` tag, excluding only `lifecycle` does not remove it
from the default tool set.

Existing metadata-only configurations such as `MCPConfig(name="Support")` need
`default_tools=True`. Existing custom component integrations that resume paused
runs or request cancellation must add `lifecycle_tools=True`. Ordinary session
follow-ups do not need lifecycle tools. Custom configurations can drop redundant
`default_tools=False` and `lifecycle_tools=False` arguments.

Bare `MCPConfig()` raises an actionable error: supply `tools=[...]` or opt in to
default tools. Tags only filter enabled default tools; `include_tags={"core"}`
also needs `default_tools=True`. The deprecated aliases follow the same defaults.

## Server name, version and instructions

Run [server_identity.py](server_identity.py). The public card at `http://127.0.0.1:7777/mcp/server-card` shows **Acme Support**, version **1.4.0** and the eight default tools. The MCP name can differ from the AgentOS name, **Support AgentOS**. If omitted, the MCP name and version default to the AgentOS settings.

A legacy client’s `initialize` response also carries instructions to use `run_agent` with `support-agent`. Ask how many seats the demo plan includes. Look for five. The card advertises schemas and descriptions. Use `tools/list` for the connected client’s tools. Set `server_card=False` to disable the public card.

Behind a proxy or load balancer, set the public endpoint explicitly:

```python
mcp=MCPConfig(default_tools=True, name="Acme Support", server_card_url="https://docs.agno.com/mcp")
```

Without it the URL is derived from the request, and `X-Forwarded-Host` is honoured only
when that hostname is itself listed in `allowed_hosts` — the card is publicly cacheable,
so an unvalidated forwarded host is never echoed into it.

```bash
python cookbook/05_agent_os/14_mcp/server_identity.py
```

## Agents as tools

Start [agents_as_tools.py](agents_as_tools.py) and inspect the server card. Only `chief` and `deep_research` are available over MCP. The first tool uses the agent ID. The second uses `researcher.as_tool(...)` to set a name, title, description and behavior hints. Repeated calls append session entries.

```bash
python cookbook/05_agent_os/14_mcp/agents_as_tools.py
```

Pass a `message` such as “Source A says six weeks. Source B says four. What do they disagree on?” to `deep_research`. The agent compares supplied evidence. Return its `session_id` with your next question. Try `chief` with a project update and ask for a decision.

The named components use the same session, progress and scope checks as the corresponding default run tools. Permissions use the underlying ID, such as `researcher`. The structured result includes that ID. Teams and workflows can also be served as tools. Components must be part of the AgentOS roster. Duplicate tool names fail at startup.

Tool names (a bare component's id, or the `as_tool` override) must start with
a letter or underscore and contain only letters, digits, hyphens, and
underscores (at most 128 characters) -- the shape OpenAI, Anthropic, and
Gemini all accept. A name outside that shape fails at startup with a suggested
clean one; auto-derived ids from names like "Research & Writing Team" are the
usual trip.
Pick MCP-safe ids before a deployment accumulates sessions: sessions and
memories are keyed by the id, so changing it later is a migration. The exposed
tool list is fixed at startup: components added to a live deployment (resync)
are immediately runnable through the generic run tools where those are served,
but appear as named tools only after a restart -- and with
`default_tools=False` a component added after boot is unreachable over MCP
until the restart. If enabled, the lifecycle tools are bounded to the components published at build time.

To support paused (human-in-the-loop) runs over a custom MCP surface, set
`lifecycle_tools=True`. This adds `continue_run` and `cancel_run` alongside the
exposed components. The paused result's structuredContent carries the component
id, run_id, session_id, and requirements that `continue_run` needs. The added pair
only acts on runs of the published components: on a custom server, runs of roster
components you left off `tools=` cannot be resumed or cancelled over MCP.
Without this opt-in, clients see exactly the configured tools, and paused runs
include guidance to resume over the REST API or enable lifecycle tools.

## Sharing tool results

Use `from agno.tools import ToolResult, tool` and annotate the function with
`-> ToolResult`. Agents and teams read `content`. MCP clients get that text
plus any media. Pass a dictionary or a Pydantic model as `structured_content`
to publish a separate JSON object, including `{}`. Agno uses public aliases
and includes default values. To omit unset fields, pass the result of
`model_dump(mode="json", by_alias=True, exclude_unset=True)` explicitly.

`@tool(output_schema=Book)` publishes the successful response schema and
validates the object without rewriting it. A Pydantic model or a
`typing_extensions.TypedDict` with `NotRequired` fields works. A missing or
invalid object fails the call and logs the fields at fault. A return annotation
that rules out `ToolResult` is refused when the tool is defined. Pydantic models reject undeclared output fields
unless configured to allow extras. A TypedDict can retain extra keys, so only
include public data. Changing the schema also changes the tool cache key.

Agno keeps metadata separate when an object is supplied. Without one, a successful
untyped result still publishes `content` and any nonempty `metadata` together.

For an expected failure, return `ToolResult(content="No match", is_error=True)`.
The failed call stays out of the cache. The model can recover and MCP receives
`isError=true` without validating the success schema. Use `mcp_error` when
MCP needs different text, for example if the model expects JSON. Let unexpected
exceptions propagate so the server can log them. For a tool annotated
`-> ToolResult`, MCP clients then see a generic message instead of the exception
text. A `RetryAgentRun` or `StopAgentRun` message still reaches them. Keep authorization, quotas
and writes in the shared implementation because direct MCP calls bypass agent
hooks.

Keep a plain Python function if existing callers expect a string. For example,
let `lookup(name)` return a `ToolResult`, register `tool(output_schema=Book)(lookup)`
once, and keep `find_book(name)` as a thin function returning `lookup(name).content`.
For async functions use `(await lookup(name)).content`. The decorator returns
an Agno `Function`. Direct Python calls go to the original callable.

## Custom and scoped surfaces

[custom_tools.py](custom_tools.py) publishes only `ask_workspace` through `MCPConfig(tools=[...])`. See the [local request](#run-a-local-server) above. Its input schema exposes only `question`. AgentOS supplies `user_id` from the authenticated request when available. The local example is open and provides no verified caller identity. The tool’s annotations describe the hosted model call and local session write. They grant no permissions.

### Save and read a preference

Stop any other server on port 7777. This server has no authentication. All clients can read, edit and delete the same data in `tmp/mcp_toolkit.db`. Use fictional preferences.

```bash
uv pip install -e 'libs/agno[os,mcp,sqlite]' openai
python cookbook/05_agent_os/14_mcp/toolkit_tools.py
```

In a second terminal, call two tools directly. Neither call needs a model key.

```bash
tools=http://127.0.0.1:7777/mcp/server/tools
curl -sS -H 'Content-Type: application/json' -d '{"arguments":{"memory":"Use numbered steps."}}' "$tools/add_memory/run"
curl -sS -H 'Content-Type: application/json' -d '{"arguments":{}}' "$tools/get_memories/run"
```

Look for `Use numbered steps.` in both responses. Open [the server card](http://127.0.0.1:7777/mcp/server-card) to see the four tool schemas. AgentOS supplies `run_context` on the server. Stop the server with Ctrl+C. See [secure_mcp.py](secure_mcp.py) before sharing a deployment.

`toolkit_tools.py` passes a whole `Toolkit` instead of a single tool. AgentOS
flattens it into one MCP tool per method -- `MemoryTools(enable_think=False,
enable_analyze=False)` becomes `get_memories`, `add_memory`, `update_memory`,
and `delete_memory` -- the way an agent takes a toolkit apart. Each flattened name goes through the same
collision check as a hand-written custom tool, so a toolkit method named like a
default tool (`WorkflowTools` really does register `run_workflow`) fails at
startup instead of silently replacing it. Narrow the published set with the
toolkit's own `include_tools` / `exclude_tools`.

Toolkit methods take framework arguments: every `MemoryTools` method declares
`run_context: RunContext`. Those are kept out of the client-facing schema and
filled server-side at call time, so `add_memory` publishes just `memory` and
`topics` while its body still receives a context carrying the authenticated
caller. This is not only about tidiness -- pydantic cannot build a schema for a
`RunContext`, so a visible one would stop the server from starting. The same
rule hides `Agent`- and `Team`-typed arguments, which arrive as `None` because
an MCP call runs outside any component. Media arguments stay visible: nothing on
this surface has run media to inject, so hiding one would leave it fillable by
nobody. So does a toolkit method's own `user_id` -- agno fills identity from the
RunContext, never by that name, so a `user_id` argument on a toolkit method is a
domain value (`ZoomTools` asks which account to read) and stays the caller's to
send. `user_id` on a tool you wrote for this surface is still filled from the
JWT subject, as before.

The identity in that RunContext is only as good as the deployment's
authorization: without `AgentOS(authorization=True, ...)` there is no JWT
subject, the resolved caller is `None`, and every client shares one identity.
Configure authorization before serving a toolkit whose data is per-user.

This server runs each tool call directly, so a toolkit's `connect()` and
`close()` never fire and every call is handed a fresh `RunContext`. The shipped
connection-managing toolkits (`PostgresTools`, `RedshiftTools`) connect
themselves on use and are unaffected. A toolkit whose state is keyed on the run
is not: `CodeMode` keys its kernel by `session_id`, so over MCP it would start a
kernel per call and accumulate nothing. Serve that one over REST, where a run
owns the session.

A tool whose approval gate this surface cannot honour is refused at startup
rather than published without it. `requires_confirmation`, `requires_user_input`
and `external_execution` all live in the call path an MCP request bypasses, so
`Workspace(root=".")` -- whose `delete_file` and `run_command` are
confirmation-gated -- fails fast and names the knob that frees it. Serve the
read-only surface (`allowed=["read", "list", "search"]`) instead.

`secure_mcp.py` demonstrates the full security configuration:

- `include_tags={"core", "session"}` followed by
  `exclude_tags={"session"}` leaves the six core tools.
- `result_mode="full"` returns the complete run object for programmatic
  clients.
- `allowed_hosts=[]` in the default environment enables host and Origin
  validation with only the built-in localhost allowances. Set
  `MCP_ALLOWED_HOSTS=agentos.example.com` for a deployment or tunnel.
- `authorize=` receives the authenticated principal and rejects callers
  outside the `sa:secure-mcp-client-*` integration namespace before a tool or
  model runs.

Use the same private `OS_SECURITY_KEY` in both terminals. Set `OPENAI_API_KEY`
only on the server. The client makes a paid agent request and creates a
short-lived service account in `tmp/secure_mcp.db`. It revokes that account
in a `finally` block. If interrupted before cleanup, the token expires in a day.

```bash
# First terminal
python cookbook/05_agent_os/14_mcp/secure_mcp.py
```

```bash
# Second terminal
python cookbook/05_agent_os/14_mcp/secure_mcp.py --client
```

The client targets `127.0.0.1:7777`. Look for the service principal,
six tool names without session access, a message count, an answer and
confirmation of revocation. Stop the server with Ctrl+C.

You may see a startup warning about `authorization=False`. The service
account middleware supplies the principal for this example without JWT
authorization.

The client authenticates `POST /service-accounts` with `OS_SECURITY_KEY`,
receives the one-time `agno_pat_` value, and passes it to FastMCP as a bearer
token. The PAT resolves to `sa:<account-name>`; that verified identity is what
the `authorize` callback sees. This uses a synchronous OS-level `SqliteDb`
because service accounts live on `AgentOS(db=...)`, not merely on an
agent-attached database. See [Service accounts](../07_security/README.md#service-accounts)
for issuance, default permissions and revocation.

## Paused runs and elicitation

Start [elicitation.py](elicitation.py) in one terminal. In another, leave `AGENTOS_MCP_URL` unset and run [elicitation_client.py](elicitation_client.py). Try `y` for the restart and `3` for the replica count. Look for two completed simulations. Try `n` for the first request on a second run. With `auto team`, look for **Operator** in both prompts. No service changes.

With `auto workflow`, enter a version such as `1.2.0`, approve the simulated deployment and confirm the restart. Try declining deployment on the next run. The workflow cancels before the restart step.

When an agent, team or workflow run pauses for a confirmation or user input, and the MCP client
supports elicitation, AgentOS asks the client's user and continues the run in the same
tool call. Clients without elicitation still get the PAUSED result and `continue_run`.

| Paused on | Asked as | Answer |
|---|---|---|
| A tool that needs confirmation | A yes or no (`confirm`) and an optional `note` | Yes runs the tool. No or decline rejects it. Cancel leaves the run paused. |
| A tool that needs user input | A form with one field per input (text, number, yes/no) | Accept fills the fields. Decline rejects the call, as a declined confirmation does. Cancel leaves the run paused. |
| A workflow step that needs confirmation | A yes or no (`confirm`) and an optional `note` | Yes runs the step. No or decline rejects it, and the step's `on_reject` decides what follows (`skip` by default, or `cancel`, `retry`, `else`). Cancel leaves the run paused. |
| A workflow step that needs user input | A form with one field per input; a field with `allowed_values` is a pick from them | Accept fills the fields. Decline or cancel leaves the run paused. |
| A router that lets the user pick one route | A pick from the route names (`route`) | Accept takes the route. Decline or cancel leaves the run paused. |
| A step's output review | A yes or no (`confirm`) with the start of the output, and optional `note` feedback | Yes accepts the output. No or decline rejects it, and the note reaches a retried step. Cancel leaves the run paused. |
| An agent or team paused inside a workflow step | Its own question, starting with the step's name | As for that agent or team |
| An MCP tool asking the person to open a link (`pause_on_elicitation=True` on the agent's or a member's MCPTools) | Not asked yet | The PAUSED result, whose text says to open the link, then continue with `"confirmation": true` or decline with `"confirmation": false` |
| External execution, user feedback, an admin approval, a router that takes several routes, a step error | Not asked | The PAUSED result, as before |

Both protocols work. On `2025-11-25` and earlier AgentOS asks over the open call. On
`2026-07-28` it returns `InputRequiredResult`, and the client's retry continues the run.

- Agents and teams: `run_agent`, `run_team` and an agent's or team's own tool. A team asks about
  its own tools and its members' too; a member's question starts with the member's name
  ("Operator: Allow restart_service to run ...?"), and the answer is routed back to the member.
- Workflows: `run_workflow` and a workflow's own tool. A workflow asks about the step it is paused
  on, and an agent's or team's question inside a step starts with the step's name
  ("restart: Allow restart_service to run ...?").
- `MCPConfig(elicit_on_pause=False)` always returns the PAUSED result.
- Legacy clients need the server-to-client channel, so `stateless=True` turns asking off
  for them; modern clients still get asked.

```bash
python cookbook/05_agent_os/14_mcp/elicitation.py
python cookbook/05_agent_os/14_mcp/elicitation_client.py          # legacy
python cookbook/05_agent_os/14_mcp/elicitation_client.py auto     # 2026-07-28
python cookbook/05_agent_os/14_mcp/elicitation_client.py auto team  # the team, run_team
python cookbook/05_agent_os/14_mcp/elicitation_client.py auto workflow  # the workflow, run_workflow
```

### Single worker

Nothing to set: asking is on by default. With `MCPConfig`, the default tools are opt-in,
so publish them alongside it:

```python
agent_os = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, elicit_on_pause=True))
```

### Multi-worker deployment

Nothing to configure. On `2026-07-28` each question's key names the paused run, and the
client sends the keys back with its answers, so any worker that shares the database can
take the answer. The keys come from the client, so they are not trusted: an answer is
checked as `continue_run` checks a call, against the caller's scopes and session ownership
and the approval gate, and an answer naming someone else's run is refused.

- An answer is checked against the run as stored: it continues the run only while the run
  still waits on the requirements it answers, so a late or replayed answer to a pause the
  run has left is not applied. A legacy answer reads the run again after the user answers.
- Within one worker, a second answer or `continue_run` for a run already being continued
  waits for the first and returns the stored run. Two workers answering the same run at the
  same moment can both continue it, as with the REST `/continue` route.
- Legacy clients (`2025-11-25` and earlier) answer over the open call on the worker that
  asked.

## Agents, teams and workflows as MCP tasks

Use a separate terminal for the client. Install the task extension in its environment with `uv pip install -e 'libs/agno[mcp-tasks]'`. Keep FastMCP and FastMCP Tasks on compatible versions. Leave `AGENTOS_MCP_URL` unset for port 7777.

Start [tasks.py](tasks.py), then run [tasks_client.py](tasks_client.py). Look for a task ID and a report title and summary. Enter `y` to simulate publication or `n` to decline. The tool simulates publication locally. With `team`, the Report Writer asks for approval. With `cancel`, the client requests cancellation and waits for the final state.

With `workflow`, look for the `write_report` step in the approval request. Try the same client with either the SQLite server or the durable queue below.

With `MCPConfig(default_tools=True, enable_tasks=True)`, a client on the 2026-07-28 protocol can request a task from `run_agent`, `run_team`, `run_workflow` or the component’s own tool. The client receives a task ID while the run continues.

| Client sends | AgentOS |
|---|---|
| `tools/call` asking for a task | Checks the caller, starts a background run, returns its task id |
| `tasks/get` | Reports the stored run: `working`, `completed` with the result, `failed`, `cancelled`, or `input_required` with its questions |
| `tasks/update` | Applies the answers and continues the run |
| `tasks/cancel` | Cancels a working run; a finished task keeps its final status, and a paused one stays paused (see below) |

```python
agent_os = AgentOS(agents=[agent], db=db, mcp=MCPConfig(default_tools=True, enable_tasks=True))
```

```bash
python cookbook/05_agent_os/14_mcp/tasks.py
python cookbook/05_agent_os/14_mcp/tasks_client.py          # answer and print the result
python cookbook/05_agent_os/14_mcp/tasks_client.py cancel   # cancel instead
python cookbook/05_agent_os/14_mcp/tasks_client.py team     # the team, run_team
python cookbook/05_agent_os/14_mcp/tasks_client.py workflow # the workflow, run_workflow
```

### Share a durable queue

Stop the single-worker server first. [tasks_durable.py](tasks_durable.py) needs a dedicated PostgreSQL database. Install `uv pip install -e 'libs/agno[os,mcp,openai,postgres]'` in the server environment. Set `MCP_TASKS_DB_URL` to the same private SQLAlchemy connection URL in both server terminals. Use the `postgresql+psycopg` driver and a disposable database where Agno can create its run and queue tables.

```bash
# Worker one
python cookbook/05_agent_os/14_mcp/tasks_durable.py
```

```bash
# Worker two
python cookbook/05_agent_os/14_mcp/tasks_durable.py --port 7778
```

```bash
# Client
AGENTOS_MCP_URL=http://127.0.0.1:7778/mcp python cookbook/05_agent_os/14_mcp/tasks_client.py team
```

Either worker can claim a queued report. Each client invocation creates a fresh task. To follow one task on a different worker, retain its task ID and poll that ID from a client with the same identity and permissions.

- The task is the run: there is no separate task store. Every tasks method checks the
  caller's scopes and that they own the run, as `cancel_run` does, and an id they cannot
  reach reads as not found. `tasks/get` needs `agents:read` (`teams:read` for a team, `workflows:read` for a workflow), as
  reading a run over REST does, so a caller with only `agents:run` gets the ordinary blocking
  call instead of a task.
- `tasks/update` applies the same approval gate as `continue_run`: a run still awaiting an
  admin's approval refuses the answer.
- The run is a background run, as REST `background=True` runs are. With a durable queue
  (`QueueConfig(durable=True)`) it is a ticket any worker can claim, carrying the caller's
  authorization, and it survives a restart. Without one it runs on the worker that accepted
  it, and a restart of that worker loses it: its task keeps reporting `working`. AgentOS logs
  a warning at startup when tasks are on without a durable queue. MCP tasks add no
  requirement beyond the AgentOS queue configuration you already have.
- Any worker that shares the database answers `tasks/get`, `tasks/update` and `tasks/cancel`.
  Cancelling a run on another worker without a durable queue needs `QueueConfig(redis=...)`,
  as REST cancels do.
- A paused run asks through the task when it can be asked (see Paused runs and elicitation):
  answer every question in one `tasks/update`. On a durable queue the answer moves the run's
  ticket, so a repeated or concurrent answer continues the run once on any worker. Without
  one, a worker continues the run once: a repeated answer waits for the first, and the task
  reports `working` meanwhile; answers on two workers at the same moment can both continue
  it. A declined or dismissed question is declined: an agent's or team's call is rejected and
  the run goes on. A pause the task cannot ask about (an admin approval, an external tool
  result) keeps the task `working`, naming the run for `continue_run`; once the run is
  continued, the task completes with its result.
- A workflow step's form or route pick has no decline of its own: declining it leaves the run
  paused, and every worker asks the question again, so `tasks/get` reports `input_required`
  until it is answered, through `tasks/update` or `continue_run`.
- A cancel is cooperative: the run stops at its next checkpoint, such as the end of the
  current model call, and `tasks/get` says `working` until it has.
- A paused run is not cancelled yet: `tasks/cancel` returns without an error, but the run stays
  `PAUSED` and the task keeps its status (`input_required`, or `working` for a pause it cannot
  ask about). Answer it, or continue it, to end the task. REST and `cancel_run` behave the same
  on a paused run.
- Agents, teams and workflows, and only those with a database. A client that does not ask for a
  task, or a component without a database, gets the ordinary blocking call. A team's task asks
  about its members' pauses too, each question naming the member, and a workflow's task about
  its steps and the agents and teams inside them, each naming the step. The client side needs
  `pip install 'agno[mcp-tasks]'`; the server needs nothing extra.

## Stateless transport

Run [stateless.py](stateless.py). Call `run_agent` with `agent_id="stateless-agent"` and a message such as “The project is called Maple.” Pass the returned `session_id` with the follow-up “What is the project called?” Look for Maple. Compare the legacy `initialize` response with [server_identity.py](server_identity.py). The stateless response omits `Mcp-Session-Id`.

`stateless.py` sets `MCPConfig(default_tools=True, stateless=True)` to disable
transport sessions for legacy clients (protocol `2025-11-25` and earlier).
Modern requests (`2026-07-28`) are always sessionless: the SDK routes them without
an initialization handshake or `Mcp-Session-Id`, regardless of this flag.

| Client protocol | Default settings | `stateless=True` |
|---|---|---|
| `2026-07-28` | No transport session | No transport session |
| `2025-11-25` and earlier | Transport session, unless overridden in FastMCP settings | No transport session |

Legacy stateless mode loses the server-to-client request channel and SSE
resumability. Request-scoped progress still works. Modern MCP uses multi-round-trip
responses for interactive input and `subscriptions/listen` for opted-in change
notifications; stateless does not mean streaming is disabled.

Only `stateless=True` is forwarded to FastMCP. Leaving it false preserves
`fastmcp.settings.stateless_http`, including `FASTMCP_STATELESS_HTTP` overrides.
The flag does not change Agno's conversation `session_id`, persisted history, or
run state. Multiple workers still need shared application storage and run
coordination; the SQLite cookbook is for local development.

See the [MCP HTTP specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
and [Python SDK deployment guide](https://py.sdk.modelcontextprotocol.io/run/deploy/).

```bash
python cookbook/05_agent_os/14_mcp/stateless.py
```

### Claude Desktop and stdio-only clients

Store the PAT outside the JSON file and bridge the remote streamable-HTTP
server with `mcp-remote`:

```json
{
  "mcpServers": {
    "agentos": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://agentos.example.com/mcp",
        "--header",
        "Authorization:${AUTH_HEADER}"
      ],
      "env": {
        "AUTH_HEADER": "Bearer agno_pat_replace_me"
      }
    }
  }
}
```

Clients with native remote-MCP support can send the same
`Authorization: Bearer agno_pat_...` header directly.

## OAuth connectors

Each OAuth example passes a provider through `mcp_auth=`. Start one server at a time with `OPENAI_API_KEY` set. Use the exact public HTTPS origin configured in `AGENTOS_URL`. These examples bind to `127.0.0.1:7777`. Route the MCP and provider endpoints through your trusted proxy. Protect the other AgentOS routes separately. The server card is public by default.

An unauthenticated `/mcp` request receives a challenge. Inspect `/.well-known/oauth-protected-resource/mcp` on the configured origin for discovery. With an authorized client, call `run_agent` with the appropriate ID and a sample message such as “The launch review moved to Thursday.” Use `oauth-assistant` for the built-in server, `signed-in-assistant` for Agno or `authkit-assistant` for WorkOS.

### Built-in authorization server

`oauth_builtin.py` uses `AgentOSBuiltinAuth.from_env()`:

```bash
export AGENTOS_URL=https://agentos.example.com
export MCP_CONNECT_SECRET=$(openssl rand -base64 32)
export AGENTOS_MCP_SIGNING_KEY=$(openssl rand -base64 32)  # optional
python cookbook/05_agent_os/14_mcp/oauth_builtin.py
```

`AGENTOS_URL` must be the public origin the connector reaches.
`MCP_CONNECT_SECRET` must contain at least 16 characters. If supplied, the optional signing
key needs at least 32 high-entropy characters. When it is unset, AgentOS
generates and persists one. SQLite is suitable for this local lesson.
Production should pass a synchronous `PostgresDb` at the AgentOS level so
OAuth clients, codes, signing keys, and rotating refresh tokens survive
restarts and are shared by replicas. Async databases and agent-only databases
cannot back the built-in authorization server.

The built-in server owns `/register`, `/authorize`, `/token`, `/revoke`, and
`/mcp-auth/consent`, along with its OAuth metadata routes. Paste the public
`https://agentos.example.com/mcp` URL into the connector. The consent page
asks for your email and for `MCP_CONNECT_SECRET`. The email becomes your user
id on this AgentOS, so each person who connects is their own user. The email
is typed, not proven: anyone who holds the secret can connect as any email, so
share the secret only with people you trust to be any user. For a proven
email, use `oauth_agno.py`. A connection made before the page asked for an
email stays the `__oauth__:<client_id>` user until that person connects again.

`AgentOSBuiltinAuth(require_email=False)` (also `from_env(require_email=False)`)
turns the email off: the page asks for the secret only and every connection
from one client is the shared `__oauth__:<client_id>` user. Use it for an
AgentOS one person uses, or one whose connections are meant to share a user.

### Sign-in with Agno

`oauth_agno.py` uses `AgentOSAuth.from_env()`:

```bash
export AGENTOS_URL=https://agentos.example.com
export AGENTOS_MCP_SIGNING_KEY=$(openssl rand -base64 32)  # optional
python cookbook/05_agent_os/14_mcp/oauth_agno.py
```

Register the AgentOS on os.agno.com at the `AGENTOS_URL` address. The consent page sends the person to `https://os.agno.com/connect/mcp`
to sign in. Agno sends the browser back to `/mcp-auth/agno/callback` with a
one-minute assertion for that callback URL, signed with the key of the AgentOS
Agno matched. AgentOS checks it, then shows an approve page that names the
verified email. Approve connects the client with the same case-sensitive user ID as their API token. There
is no connect secret.

Who can sign in follows the AgentOS's JWT auth:

- With JWT verification keys (`JWT_VERIFICATION_KEY`, `JWT_JWKS_FILE`, the
  keys in `AgentOS(authorization=Authorization(verification_keys=...))`, or the
  keys of a `JWTMiddleware` you add to the app yourself), the sign-in page gets
  their thumbprints. Agno signs only for the AgentOS
  registered with one of those keys, in an organization the person belongs to.
  AgentOS verifies the assertion with its own keys and makes no call to Agno.
- Without them, Agno signs for the AgentOS registered at this address in one of
  the person's organizations. AgentOS checks the signature against
  `https://os-api.agno.com/api/v1/operating-systems/<os_id>/jwks.json`, where
  `os_id` comes from the assertion. Any Agno account that has this address
  registered can connect under its own email. With `OS_SECURITY_KEY` set and no
  JWT keys, the AgentOS still starts and MCP sign-in returns 503. Sign-in also needs
  an RSA key when REST uses JWT authentication. An explicit REST JWKS file takes
  precedence over the environment file.

If a reverse proxy or third-party middleware protects REST, pass the organization's RSA
public keys with `AgentOSAuth(verification_keys=[...])`. AgentOS can only discover keys
from Agno's own JWT middleware. If the proxy enforces permissions, configure the
shared connector scopes explicitly as well.

When you mount AgentOS inside a parent FastAPI app, run the AgentOS lifespan
from the parent lifespan. The child can inspect only its own middleware. Pass
the parent's trusted RSA keys to the child and select the connector grant:

```python
mcp_auth = AgentOSAuth(verification_keys=[organization_public_key], scopes=[])
```

To accept existing API bearer tokens on the child MCP endpoint, configure the child
with the same JWT validator and claim settings as REST.

Agno verifies the user's email. When AgentOS enforces authorization, the connector
receives no token scopes by default. AgentOS still checks the user's local roles.
For a permission every connector user should have, set an explicit shared grant, for
example `AgentOSAuth.from_env(scopes=["sessions:read"])`. On a deployment that uses
only token scopes, users need an explicit grant to call scope-protected tools.

Use a root origin such as `https://agentos.example.com` for `AGENTOS_URL`.
Path-prefixed deployments cannot use Agno sign-in yet.

Reconnect after changing the public origin, sign-in method, trusted RSA keys, or
shared scope grant. Without pinned keys, changing the Agno API URL also requires
a fresh sign-in.
Pending approvals, codes, and tokens are scoped to the policy that issued them.

`AGNO_SIGN_IN_URL` and `AGNO_OS_API_URL` point the sign-in page and the key sets at
another Agno environment; both must be https, or http on localhost.
`AgentOSAuth()` with no arguments reads the same variables. Only `from_env()`
also reads `AGENTOS_MCP_SIGNING_KEY`.

The database, signing key, routes and tokens work as they do for the built-in
server. Tokens already issued keep working while os.agno.com is down. Only new
sign-ins need it. Each successful refresh gives the client a new refresh token
valid for `refresh_token_ttl` (30 days by default). A client that renews in time
can stay connected. Each access token is valid for the shorter of `access_token_ttl`
and `refresh_token_ttl`. After the refresh window passes, sign in again.

AgentOS checks its local user directory on MCP requests and applies local roles
when authorizing tools. To end a user's access, disable them in the AgentOS user
directory. Removing them from the Agno organization alone does not end an
existing connection.

Tokens the built-in server issued do not work with `AgentOSAuth`, even on the
same database and signing key, because their email was typed and not proven.
After a move from `oauth_builtin.py` to `oauth_agno.py`, each person connects
again and signs in.

### WorkOS AuthKit

`oauth_authkit.py` leaves authorization to an AuthKit tenant:

```bash
export AUTHKIT_DOMAIN=https://your-tenant.authkit.app
export AGENTOS_URL=https://agentos.example.com
python cookbook/05_agent_os/14_mcp/oauth_authkit.py
```

Enable Dynamic Client Registration in AuthKit, register the public `/mcp`
resource indicator, and emit AgentOS scopes in the token's `scope` or `scp`
claim. A token carrying only `openid`, `profile`, and `email` authenticates but
cannot call the AgentOS tools; typical connector scopes are `config:read`,
`agents:run`, `teams:run`, `workflows:run`, and `sessions:read`.
