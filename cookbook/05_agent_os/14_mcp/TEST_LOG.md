# Test Log: 14_mcp

## 28 December 2026 · Workflow questions and task approval

**PASS** Ran the clients against in-process MCP servers with scripted model replies and network access blocked. The release workflow accepted a version and asked for deployment and restart approval on both legacy and auto protocols. Declining deployment cancelled the run before restart. For the report workflow, agent and team, the task client handled approval, refusal and cancellation. A second worker completed the queued tasks with temporary SQLite and an in-memory queue in place of PostgreSQL. All 185 focused MCP tests passed. No live model, deployment or PostgreSQL service was used.

## 28 December 2026 · Look up a book, inspect an order and save a preference

**PASS** Ran the in-memory book lookup and the local order client for A101 and A102. With no model key, the toolkit server card listed four memory operations without run_context. Posted a sample preference to add_memory and read it back with get_memories against temporary SQLite in both environments. Local protocol checks included confirmation, cancellation, stateless requests and task handling. OAuth provider sign-in, hosted inference and a live durable queue were outside this check.

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### shared_tool_result.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/14_mcp/shared_tool_result.py` from the repository root.

**Result:** The example imported silently and ran twice without a key. The in-memory FastMCP client received both the shelf number and a structured book. Looking up Almanac returned an MCP error. No model was invoked.

---

## Offline checks, 2026-12-25

Development and demo Python both passed. Imports were silent with optional SDKs hidden. Direct launches reached loopback app factories with Uvicorn intercepted. All checks ran in temporary directories with networking blocked. No live services or model calls.

### toolkit_tools.py

**Status:** PASS

**Description:** Called the actual FastMCP server through an in-memory client using a temporary SQLite database.

**Result:** The four advertised tools added, listed, updated and deleted a sample preference. Client-supplied run_context failed validation.

---

## Earlier checks

### basic.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/14_mcp/basic.py`. Start the local MCP server and request a simulated billing restart.

**Result:** Both environments paused before tool execution with temporary SQLite and simulated model responses. After confirmation the real tool returned its simulation result to the model.

---

### mcp_client.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/14_mcp/mcp_client.py`. Connect to basic.py and repeat with `--cancel`.

**Result:** FastMCP discovered the agent, continued one paused run, read one saved run and acknowledged cancellation on a fresh run in both environments. Five nonmatching confirmation inputs were refused.

---

### secure_mcp.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/14_mcp/secure_mcp.py`. Start the protected server, then repeat the command with `--client`.

**Result:** In both environments the local server rejected the root key at MCP and an untrusted host. A temporary account saw six tools and received a full run with messages. Revocation succeeded after both the simulated answer and a forced client error. No live model requests.

---

Tested on 2026-07-24 against Agno source commit
`a463d3be3563d30d11d32d4f0f9dc23ccefdb4d2`.
`agents_as_tools.py` first tested LIVE on 2026-08-27 on the
`feat/mcp-agents-as-tools` branch (pre-lifecycle: `tools/list` showed exactly
`chief` and `deep_research`), alongside the folder-wide move to the `mcp=` /
`MCPConfig` / `default_tools` spellings (behavior unchanged; the old spellings
remain accepted aliases). Re-run LIVE on 2026-08-28 after the lifecycle
ride-along and the review-round fixes landed; the entry below records the
2026-08-28 run. Re-run LIVE again on 2026-08-30 after tool presentation
metadata (`title`, `annotations`) landed -- see the entry below the first.
`toolkit_tools.py` added and first tested LIVE on 2026-08-29, when a
`Toolkit` passed to `MCPConfig.tools` began flattening into one MCP tool per
method with the framework's own arguments filled server-side.

### agents_as_tools.py

**Status:** PASS

**Test mode:** LIVE (2026-08-28)

**Description:** Started the checked-in server (two gpt-5.6-luna agents,
`default_tools=False`, one exposed bare and one via
`researcher.as_tool(name="deep_research", description=...)` in
`MCPConfig(tools=[...])`) and drove it with a FastMCP streamable-HTTP client:
listed tools, checked the generated schemas and descriptions, ran `chief`
twice -- once sessionless, once continuing the returned session.

**Result:** `tools/list` returned `chief`, `deep_research`, and the riding
lifecycle pair (`continue_run`, `cancel_run`) introduced after the first run
of this cookbook. The `chief` tool carried the agent's own description plus
the session sentence; `deep_research` carried the as_tool override pitch. The
client-facing schema was `message` (required), `session_id`, `user_id`;
structuredContent carried `agent_id` ("chief") alongside
run_id/session_id/status, and (verified in a same-day re-run after the fix
landed) mirrors the answer text in its `content` key, so structuredContent-
rendering clients show the answer. The sessionless call minted a session and
completed with content "Earth"; the follow-up call on the returned session_id
recalled "Earth", proving live session continuity through the exposed tool.
The same re-run verified the publication bound on the riding pair:
`cancel_run` acted on the published `researcher` but refused an id outside
the publication list with the "published components" error.

---

### agents_as_tools.py (tool presentation metadata)

**Status:** PASS

**Test mode:** LIVE (2026-08-30)

**Description:** Re-ran the checked-in server after `title` / `annotations`
landed on `as_tool`, and drove it with a FastMCP streamable-HTTP client:
listed tools and read the presentation each one publishes, then called both
exposed tools.

**Result:** `tools/list` returned `chief`, `deep_research`, `continue_run`,
`cancel_run`. `chief` (bare) titled itself from the agent name and carried
the published-component defaults (`readOnlyHint` false, `destructiveHint`
true, `openWorldHint` true). `deep_research` carried the cookbook's
`title="Deep Research"` and its annotation override (`readOnlyHint` true,
`destructiveHint` false) merged over those defaults, with `openWorldHint`
still true from the default. Every tool's title also appeared in
`annotations.title`, so a client reading either slot shows the same name.
`deep_research` then ran to COMPLETED with a minted session and answered the
question; `chief` ran to COMPLETED.

---

### agents_as_tools.py (corrected annotations)

**Status:** PASS

**Test mode:** LIVE (2026-08-30, second run)

**Description:** Re-ran after two corrections: the cookbook's `deep_research`
override no longer claims `readOnlyHint` (a run writes a session row and a run
row, so the claim was false), and every tool the server composes now states all
three of `readOnlyHint`, `destructiveHint`, and `openWorldHint` rather than
leaving the ones that "do not apply" unset.

**Result:** `tools/list` returned `chief`, `deep_research`, `continue_run`,
`cancel_run`, and every one carried all three hints with no gaps:
`chief` false/true/true (published-component defaults), `deep_research`
false/false/true plus `idempotentHint` false (its override now refines the
default instead of contradicting it -- it appends to its own session and
destroys nothing), `continue_run` false/true/true, `cancel_run` false/true/false
(it writes this deployment's own run state and reaches nothing external).
`deep_research` ran to COMPLETED.

Re-run again the same day after `cancel_run` was corrected to
`openWorldHint` true (cancelling a Remote* component's run is an outbound
call to that deployment, so "reaches nothing external" was wrong): the four
tools published false/true/true, false/true/true, false/true/true, and
false/false/true respectively, with no hint left unset.

---

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in AgentOS server on port 7777, completed
its SQLite lifespan, checked `GET /health`, and connected to `/mcp` with a
FastMCP streamable-HTTP client.

**Result:** Health returned 200. MCP discovery returned exactly the eight
built-in tools: six tagged `core` and two tagged `session`, with
`operations-agent` present in `get_agentos_config`.

---

### mcp_client.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the checked-in protocol client against `basic.py`. It
discovered the server, triggered two confirmation-required agent runs, resolved
and continued the first requirement, cancelled the second paused run, and read
the continued session back through `get_session_runs`.

**Result:** Run `d8017422-1cff-4e7c-bd53-871f4b882ad5` paused, executed
`restart_service(service=billing)` after confirmation, and completed. Run
`ce32e6dd-cb6c-456a-92a0-4d01b177213c` paused and `cancel_run` acknowledged
its cancellation intent. The continued session returned one persisted run.

---

### custom_tools.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the custom-tool server, listed its MCP surface, and
called `ask_workspace` through a FastMCP streamable-HTTP client with a live
`gpt-5.5` agent response.

**Result:** The server exposed exactly one tool, `ask_workspace`, with no
built-ins. The call returned the requested exact response, `custom MCP works`.
Re-run on 2026-08-30 after the example began declaring its presentation: the
tool published title "Ask the Workspace Agent" and all three hints
(`readOnlyHint` false -- the run persists a session, `destructiveHint` false,
`openWorldHint` true -- the agent calls a model over the network).

---

### secure_mcp.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the security-key-protected server and ran its
checked-in `--client` flow. The client verified the allow-list rejection paths,
minted a service account through `POST /service-accounts`, connected to `/mcp`
with the returned PAT, listed the scoped tools, and ran the secured agent.

**Result:** The root security key was accepted for PAT minting but rejected by
the MCP `authorize` gate with 401; an untrusted Host was rejected with 400.
PAT principal `sa:secure-mcp-client-b0ebb699ad` authenticated, exactly the six
`core` tools were visible, and full-result run
`586b12d0-5bc3-47d6-b373-ede496e9d129` completed with its message list.

---

### stateless.py

**Status:** PASS

**Test mode:** LIVE (MCP transport), MOCK (model)

**Description:** Served the cookbook and checked the transport-level effect of
`MCPConfig(stateless=True)`. A raw `initialize` POST to `/mcp` was compared
against a default-config server started from the same process, since the flag's
whole observable difference is whether the server hands back a session.

**Result:** The stateless server answered `initialize` with 200 and **no**
`mcp-session-id` response header; the default server returned 200 **with** one.
Verified on fastmcp 4.0.2 / mcp 2.1.1. The four `test_mcp_server.py` stateless
unit tests pass, covering the flag being absent by default, forwarded as
`stateless_http=True` when set, absent for plain `mcp=True`, and the field
default. The agent run itself was not exercised end to end -- no
`OPENAI_API_KEY` was set in the test environment -- so the model path is
unverified here.

---

### server_identity.py

**Status:** PASS

**Test mode:** LIVE (MCP transport), MOCK (model)

**Description:** Served the cookbook (agno from this branch, fastmcp 4.0.2 / mcp
2.1.1) and connected a FastMCP streamable-HTTP client twice, once with
`mode="legacy"` and once with `mode="auto"`, to read what a client learns about
the server at connect time.

**Result:** Both handshakes reported `server_info` name `Acme Support` and version
`1.4.0` and the full instructions string from `MCPConfig(instructions=...)`; the
legacy handshake carried them in the initialize result and the 2026-07-28
negotiation exposed the same values on the client. `tools/list` returned the
eight default tools. No `OPENAI_API_KEY` was set, so `run_agent` was not
exercised. The four unit tests in `test_mcp_server.py` cover the AgentOS
defaults, the fastmcp fallback when nothing is set, the `MCPConfig` overrides,
and the initialize response.

Re-run with the Server Card: a browser-style `GET /mcp` (Accept `text/html`)
answered 302 to `/mcp/server-card`. The card came back as
`application/mcp-server-card+json` with the extension's CORS and cache headers,
name `localhost/acme-support`, title `Acme Support`, version `1.4.0`, the
AgentOS description and the endpoint URL. With `X-Forwarded-Proto: https` and
`X-Forwarded-Host: docs.agno.com` the name became `com.agno.docs/acme-support`
and the URL `https://docs.agno.com/mcp`. A GET with `Accept: text/event-stream`
was not redirected; fastmcp answered it with its own 400 for a missing session.

---

### oauth_builtin.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructed `AgentOSBuiltinAuth.from_env()` with a synchronous
OS-level SQLite database and synthetic local deployment credentials, entered
the ASGI lifespan, and probed OAuth discovery and the unauthenticated MCP
challenge.

**Result:** `/.well-known/oauth-protected-resource/mcp` returned 200 and
`POST /mcp` returned the expected 401 with `resource_metadata`. The resolved
public route set included `/register`, `/authorize`, `/token`, `/revoke`,
`/mcp-auth/consent`, both metadata routes, and `/mcp`. A real connector login
was not claimed because no public deployment or end-user credential was used.

---

### oauth_authkit.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructed the current FastMCP `AuthKitProvider` with a
synthetic AuthKit tenant URL and local AgentOS origin, entered the ASGI
lifespan, and probed the provider-owned challenge surface without contacting a
real tenant.

**Result:** Protected-resource metadata returned 200 and unauthenticated
`POST /mcp` returned 401 with `resource_metadata`. The local route set stayed
minimal (`/mcp` plus metadata); AuthKit owns login and token endpoints. A live
AuthKit login was not claimed because no configured tenant was available.

---

### oauth_agno.py

**Status:** PASS (local Agno stand-in, 2026-12-05)

**Description:** Ran the cookbook app with SQLite in both JWT modes. The local
control plane signed assertions with an RSA key and served its public key set.

**Result:** Client registration, consent, PKCE exchange, refresh and an authenticated
MCP `tools/list` request passed in both modes. The renewed token retained the
verified account ID `Ada@Example.com`. The same flow passed again after binding
grants to the deployment origin, identity source and configured permissions.
Production Agno and hosted connector
clients still need an end-to-end release check.

---

### toolkit_tools.py

**Status:** PASS

**Test mode:** LIVE (2026-08-29)

**Description:** Started the checked-in server (`MemoryTools(db=SqliteDb(...),
enable_think=False, enable_analyze=False)` passed whole to
`MCPConfig(tools=[...], default_tools=False)`) and drove it with a FastMCP
streamable-HTTP client at `http://localhost:7777/mcp`: listed tools, read every
generated schema, added a memory, read it back, and tried to supply the hidden
`run_context` from the client.

**Result:** `tools/list` returned exactly the toolkit's four methods --
`get_memories`, `add_memory`, `update_memory`, `delete_memory` -- each carrying
its own docstring as the description. `run_context`, which every one of those
methods declares, was absent from all four schemas: `add_memory` published
`memory` (required) and `topics`, `update_memory` published `memory_id`
(required) plus `memory` and `topics`, `delete_memory` published `memory_id`
(required), and `get_memories` published no arguments at all. `add_memory`
returned `success: true` with a generated `memory_id`, and `get_memories`
returned that same memory, so the server-filled RunContext reached the tool body
-- `run_context` is a required argument of `add_memory`, so the call could not
have succeeded without it. The run was unauthenticated, so the caller it carried
was None and the memory landed in the null-user bucket; the example's docstring
and the README now say so rather than implying per-caller ownership out of the
box. Supplying `run_context` from the client was
rejected by FastMCP as an unexpected keyword argument, which is the point of
hiding it rather than merely omitting it from the docs. The server was stopped
and the SQLite file removed afterwards.

---

## Validation

- All three credential-independent server/client paths completed with live
  model and MCP protocol calls.
- The secure flow proved root-key rejection at `/mcp`, Host rejection, PAT
  principal bridging, tag scoping, and `result_mode="full"` in one live loop.
- Both credential-gated OAuth tiers passed honest construction and route
  smokes without claiming an external login.
- The six focused MCP server, lifecycle, result, OAuth, built-in auth, and
  AuthKit source suites passed 218 tests.
- Python compilation and targeted Ruff format/check passed.
- Recursive structure and stale-surface scans checked exactly 8 Python files
  with no violations.
- `git diff --check` passed for the lesson and consumed legacy MCP folder.
- All scoped servers were stopped after testing.

## Agno 3.0.x MCP defaults validation (2026-09-18)

Used an isolated `.venvs/demo` with this worktree installed, `mcp==2.1.1`, and `fastmcp==4.0.3`. Imported each cookbook, constructed its real AgentOS app, and inspected registration through a FastMCP in-memory client. Temporary local data and test-only credentials were used. These are configuration/discovery checks; no live model calls, hosted clients, database-backed public-page ingestion, or production services were exercised.

### agents_as_tools.py

**Status:** PASS

**Description:** Rechecked after making lifecycle additions opt-in: chief and deep_research are the entire MCP tool list with both default_tools and lifecycle_tools omitted.

**Result:** Application construction and exact MCP tool registration passed.

---

### custom_tools.py

**Status:** PASS

**Description:** Built the app and verified ask_workspace is the only MCP tool with default_tools omitted.

**Result:** Application construction and exact MCP tool registration passed.

---

### toolkit_tools.py

**Status:** PASS

**Description:** Built the app and verified get_memories, add_memory, update_memory, and delete_memory are the entire MCP tool list with default_tools omitted.

**Result:** Application construction and exact MCP tool registration passed.

---

### server_identity.py

**Status:** PASS

**Description:** Built the app and verified all eight default tools remain available with explicit default_tools=True.

**Result:** Application construction and exact MCP tool registration passed.

---

### stateless.py

**Status:** PASS

**Description:** Built the app and verified all eight default tools remain available with explicit default_tools=True and stateless=True.

**Result:** Application construction and exact MCP tool registration passed.

---

### secure_mcp.py

**Status:** PASS

**Description:** Built the app using a temporary root key and verified the six core tools remain available with explicit default_tools=True. The existing authorize warning still appears; PAT enforcement is covered by the framework suites, not this discovery smoke.

**Result:** Application construction and exact MCP tool registration passed.

---

## Explicit lifecycle defaults follow-up (2026-09-18)

**Status:** PASS

**Description:** Re-ran all six MCP cookbook configuration/discovery checks listed
above with `mcp==2.1.1` and `fastmcp==4.0.3`. The agents-as-tools example publishes
only chief and deep_research; default-server examples retain continuation and
cancellation. Updated the migration guidance for the next 3.0.x release.

**Result:** All six checks passed. A separate automated regression exercises real
Agent execution and SQLite history through an in-memory MCP client with an offline
model: the follow-up receives the first user message and assistant response even
though ask_product_agent is the only published tool. No live provider calls.
### inspect_tools.py

**Status:** PASS

**Description:** Added and first tested LIVE on 2026-09-29 on the
`feat/mcp-tool-run-api` branch, when `POST /mcp/server/tools/{name}/run` landed. The
tool list is read from the Server Card, which already publishes each tool's
input schema, so the runner adds no listing of its own. Ran the server and drove
it with the `--client` flow: read the eight default tools with their `required`
arrays off the card, ran `get_agentos_config` (19 ms) and `run_agent` against a
live model (2188 ms), then exercised the three failure classes.

**Result:** `get_agentos_config` returned `isError: false` with the
`support-agent` id in `structuredContent`, and `run_agent` returned the model's
answer as text. A run naming a missing agent came back HTTP 200 with
`isError: true` -- the tool ran and failed, which is a result, not a transport
error. Omitting the required `message` was refused with HTTP 400
`invalid_arguments` before the tool ran, and an unpublished name with HTTP 404
`tool_not_found`. The server logs a traceback for each of those two deliberate
failures; that is the tool erroring as intended, not the endpoint failing.

Re-run LIVE on 2026-10-05, after a timed-out call began stopping the work. With
`tool_run_timeout_seconds=5`, a 1500-word essay returned HTTP 504 at 5011 ms, the model's
own HTTP request recorded `aborted` rather than `completed` -- generation stopped instead
of finishing unobserved -- and the run was persisted as `CANCELLED`. The custom
`research` tool, which drives an agent internally, timed out the same way at 5013 ms:
the budget governs every published tool, not just the built-in ones.

---

### elicitation.py + elicitation_client.py

**Status:** PASS

**Description:** AgentOS with `mcp=True` serves an agent (`gpt-5.6-luna`) with a `requires_confirmation` tool (`restart_service`) and a `requires_user_input` tool (`scale_service`). The FastMCP client calls `run_agent` with a console `elicitation_handler`, typed in a pseudo-terminal, on `legacy` and `auto` (2026-07-28). Run on 2026-12-07.

**Result:** `legacy`: answering `y` restarted the service and `3` scaled it to 3 replicas, both COMPLETED in the same call. `auto`: the same answers gave the same results through `InputRequiredResult` and the client's retry. `auto` with `n` rejected the restart (COMPLETED, "the operation was rejected"); `five` for replicas printed "Please enter a whole number." and `4` scaled to 4. A FastMCP client without an elicitation handler still got PAUSED with the continue_run notice. No errors in the server log.

---

### tasks.py + tasks_client.py

**Status:** PASS

**Description:** AgentOS with `MCPConfig(default_tools=True, enable_tasks=True)` serves an agent (`gpt-5.6-luna`) with a `requires_confirmation` tool (`publish_report`). The client starts `run_agent` as a task with `fastmcp_tasks.call_tool_task` on `mode="auto"`, polls it, and answers its question through an async `elicitation_handler`. Run on 2026-12-08.

**Result:** Approve: the task returned at once as `working`, moved to `input_required` with "Allow publish_report to run with {...}?", and after `y` (sent with `tasks/update`) completed with the report and "Published: yes." Cancel: `tasks/cancel` while working; `tasks/get` said `working` until the run reached its next checkpoint, then `cancelled`. No errors in the server log. Re-run 2026-12-14 after moving the task methods into `mcp_tasks.py`: the server logged the warning that tasks are on without a durable queue; approve completed with the report and "Published: Yes."; cancel went `working` then `cancelled`. No errors in the server log.

---

### tasks_durable.py + tasks_client.py

**Status:** PASS

**Description:** The report agent (`gpt-5.6-luna`) with `MCPConfig(enable_tasks=True)` and `QueueConfig(durable=True)` on Postgres (pgvector on 5532). Two workers ran on ports 7777 and 7778 against the same database; `tasks_client.py` was run once against each and approved the publish. Run on 2026-12-10.

**Result:** Each worker logged "Agent queued: report-agent", so the task's run was a durable job, not an in-process background run. Each task went `working`, then `input_required` with the `publish_report` confirmation, and after `y` completed with the report and "Published successfully." `ai.agno_jobs` shows both jobs `completed` with attempt 2: the leg up to the pause, and the continuation after the answer. With SQLite the server refuses to start, as a durable queue needs a store that claims jobs atomically. Re-run 2026-12-14 after moving the task methods into `mcp_tasks.py`, two workers on 7777 and 7778 with the client on 7778: neither worker logged the no-durable-queue warning; approve completed with "Published successfully." and its job shows `completed`, attempt 2, with the answer on the ticket (the continuation went through the queue); cancel ended `cancelled`. No errors in either log.
### elicitation.py + elicitation_client.py (re-run without the continuation claim)

**Status:** PASS

**Description:** Re-run on 2026-12-16 after removing the continuation claim (answers are checked against the stored run; same-worker duplicates wait for the first continuation). Server on port 7777, client in `legacy` and `auto` (2026-07-28), answers piped on stdin.

**Result:** Both protocols: "Allow restart_service to run with {"service": "payments"}?" answered `y` completed with the service restarted; the scale form answered `3` completed with 3 replicas. Declining: the confirmation rejected the tool and the run completed ("not completed"); the declined form left the run PAUSED with the continue_run hint. Each question was asked once. No server errors.

---

### tasks.py + tasks_client.py, elicitation.py + elicitation_client.py (after merging the claim removal)

**Status:** PASS

**Description:** Re-run on 2026-12-16 after merging the continuation-claim removal into the tasks branch: a task's answer continues the run once per worker, and `tasks/get` reports `working` while this worker continues it (the run is stored as paused until the continuation saves it). Servers on port 7777; answers piped on stdin.

**Result:** Elicitation, `legacy` and `auto`: the restart confirmation (`y`) and the scale form (`3`) each completed, asked once. Tasks: the task went `working`, then asked "Allow publish_report to run with {...}?" once; after `y` it completed with the report and "Published: Yes."; cancel went `working` then `cancelled`. No server errors. `tasks_durable.py` was not re-run: Postgres was not running.

---

### elicitation.py + elicitation_client.py (teams)

**Status:** PASS

**Description:** The Operations Team (`gpt-5.6-luna`) served on port 7777, its Operator member holding `restart_service` and `scale_service`, called through `run_team` with `elicitation_client.py legacy team` and `auto team`; answers `y` and `3` piped on stdin. Run on 2026-12-17.

**Result:** Both protocols asked "Operator: Allow restart_service to run with {"service": "payments"}?" and "Operator: scale_service needs some input to continue.", and both runs completed: "The payments service was restarted successfully." and "scaled to 3 replicas". Before the team's instructions said to delegate even when details are missing, the lead sometimes asked for the replica count in chat instead of delegating (two of four `auto` runs); with them, three of three `auto` runs delegated and asked. `elicitation_client.py auto` for the agent still asked and completed both. No server errors.

---

### tasks.py + tasks_client.py (teams)

**Status:** PASS

**Description:** The Report Team (`gpt-5.6-luna`) served on port 7777 with `enable_tasks=True`, its Report Writer member holding `publish_report`, called through `run_team` with `tasks_client.py team` and `tasks_client.py cancel team`; answer `y` piped on stdin. Run on 2026-12-17.

**Result:** The team task (its id names a team) went `working`, asked "Report Writer: Allow publish_report to run with {...}?", and after `y` completed with the report and "Published: Yes". Cancel went `working`, then `cancelled`. The agent's task still asked and completed. No server errors. `tasks_durable.py` was not run: Postgres was not running.

---

### tasks_durable.py + tasks_client.py (teams)

**Status:** PASS

**Description:** Two workers (`tasks_durable.py` on 7777 and 7778) on one Postgres database with `QueueConfig(durable=True)`, both serving the Report Team and the Report Agent. `tasks_client.py team` against each worker, `tasks_client.py` (agent) against 7778, and `tasks_client.py cancel team`; answer `y` piped on stdin. Run on 2026-12-17.

**Result:** Each team task was queued ("Team queued: report-team"), asked "Report Writer: Allow publish_report to run with {...}?", and after `y` completed with "Published". The queue table shows both team tickets `completed` (the answer continued the run through its ticket) and the cancelled one `cancelled`. The agent's task asked and completed. No server errors.

---

### elicitation.py + elicitation_client.py (teams, declining)

**Status:** PASS

**Description:** `elicitation_client.py legacy team` and `auto team` with every question left empty (declined), twice each, and `auto` for the agent. Run on 2026-12-17.

**Result:** The first run, before the fix, failed: a declined form (`scale_service`'s replica count) was asked again, and the second decline raised "This requirement does not require confirmation", so the legacy call ended PAUSED. A team's continue kept the declined form open, and the server's form decline could not reject a form that already held a decision. After both fixes, every run asked each question once: "The restart ... was rejected" and "Scaling ... was not completed because a replica count was required but not provided", both COMPLETED. In a manual run the team's model then delegated the declined scale request again, which asked a new form (a new tool call, not the declined one); the team's instructions now say not to retry a declined request. With them, six runs (three `legacy team`, three `auto team`) each asked each question once and completed, and answering `y` and `3` still restarted and scaled on both protocols. No server errors.

---

### elicitation.py + elicitation_client.py (workflows)

**Status:** PASS

**Description:** The Release Workflow served on port 7777: an input step asking for the version, a deploy step that needs confirmation (`on_reject=cancel`), and an agent step (`gpt-5.6-luna`) whose `restart_service` needs confirmation. Called through `run_workflow` with `elicitation_client.py legacy workflow` and `auto workflow`, answers piped on stdin. Run on 2026-12-17.

**Result:** Both protocols asked "Which version should be released?", "Deploy this release to production?" and "restart: Allow restart_service to run with {"service": "payments"}?"; with `1.4.2`, `y`, `y` both runs completed ("Payments service restarted successfully."). Refusing the deploy ended both runs CANCELLED ("Step 'deploy' was rejected"). Before `on_reject=cancel` was set, the step's default `skip` skipped the deploy and the run went on to the restart question. Refusing the restart completed the run with the restart not performed. Leaving the version empty (declined) returned the PAUSED result for `continue_run`. `auto` for the agent and `auto team` still asked and completed. No server errors.

---

### tasks.py + tasks_client.py (workflows)

**Status:** PASS

**Description:** The Report Workflow served on port 7777 with `enable_tasks=True`, one agent step (`gpt-5.6-luna`) holding `publish_report`, called through `run_workflow` with `tasks_client.py workflow` and `tasks_client.py cancel workflow`; answer `y` piped on stdin. Run on 2026-12-17.

**Result:** The workflow task (its id names a workflow) went `working`, asked "write_report: Allow publish_report to run with {...}?", and after `y` completed with the report and "Published: Yes". Cancel went `working`, then `cancelled`. No server errors.

---

### tasks_durable.py + tasks_client.py (workflows)

**Status:** PASS

**Description:** Two workers (`tasks_durable.py` on 7777 and 7778) on one Postgres database with `QueueConfig(durable=True)`, both serving the Report Workflow. `tasks_client.py workflow` against each worker; answer `y` piped on stdin. Run on 2026-12-17.

**Result:** Each workflow task asked "write_report: Allow publish_report to run with {...}?" and after `y` completed with the report, published. The queue table shows both workflow tickets `completed` after two attempts each: the run to the pause, then the answer continuing it through its ticket. No server errors.

---

### elicitation.py, tasks.py, tasks_durable.py (workflows, re-run after the declined-question handoff)

**Status:** PASS

**Description:** Every client path re-run after a task stopped asking a declined workflow form. `elicitation_client.py` with `legacy` and `auto` for the workflow (accept, refuse the deploy, refuse the restart, decline the version), the agent and the team. `tasks_client.py` for the workflow, team and agent, answering and cancelling, and refusing the workflow's publish. `tasks_durable.py` with two workers on Postgres: the workflow through each worker, the team through 7778, the agent through 7777, and a workflow cancel. Run on 2026-12-17.

**Result:** Elicitation: the workflow completed when answered, ended CANCELLED when the deploy was refused, completed without a restart when the restart was refused, and returned PAUSED when the version was declined, on both protocols; the agent and the team (questions starting "Operator:") still asked and completed. Tasks: each task asked through tasks/get and published after `y`, cancelling went `working` then `cancelled`, and a refused publish completed unpublished. Durable: the queue table shows the two workflow tickets, the team ticket and the agent ticket `completed` after two attempts each (the run to the pause, then the answer continuing it), and the cancelled workflow ticket `cancelled`. No server errors. The cookbooks have no workflow form in a task, so the declined-form handoff is covered by the unit tests only.

---

### shared_tool_result.py

**Status:** PASS

**Description:** Ran `cookbook/05_agent_os/14_mcp/shared_tool_result.py` with the
local Agno checkout. Registered the same tool with an Agent, a Team and MCPConfig.
An in-memory FastMCP client requested one known and one missing book.

**Result:** The client received readable text and the title and shelf object
for the known book. The missing book returned the expected message with
`is_error=True`. Repeated after the registration and schema validation fixes
with the same outcome. No model calls were made.

---

## Offline verification, 2026-12-24

Used the development and demo interpreters. The checks intercepted server startup and blocked outbound connections.

### secure_mcp.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/14_mcp/secure_mcp.py`

**Description:** Connected the real FastMCP client and REST client to AgentOS with local ASGI transports and SQLite. Replaced the model with a scripted reply.

**Result:** The key alone received 401 at /mcp. An untrusted host received 400. A temporary principal accessed six core tools and a full result. Revocation was verified in the account list after success and an injected failure. No listener opened.

---

### inspect_tools.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/14_mcp/inspect_tools.py` on loopback and through the local app in both environments.

**Result:** The card listed order_id. A101 and A102 returned distinct results. An unknown order returned a friendly message. No external service or model was used. The framework tests cover malformed requests, tool errors and timeouts.

---

## AgentOS MCP servers, 25 December 2026

Both development and demo Python passed clean imports, missing-key exits and pattern checks for the ten scripts below. Runtime checks used temporary data, in-memory FastMCP, synthetic model replies and in-process HTTP. The network, browser and subprocess guards stayed active. An initial startup check blocked a telemetry lookup before connection. The servers now disable AgentOS launch telemetry and both final replays passed without a blocked attempt. No live models, authentication flows or external services were used.

The native environments use FastMCP 4.2.11 and 4.1.0 respectively. Only the task client replay in demo used separate temporary FastMCP and FastMCP Tasks 4.2.11 packages. The extension is absent in the unmodified demo environment.

### agents_as_tools.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/agents_as_tools.py` · Compared an agent published by ID with a renamed agent on the server card and in FastMCP.

**Result:** Only `chief` and `deep_research` appeared. The renamed tool retained its title, behavior hints and `researcher` ID. A direct HTTP call returned the agent ID. Both tools reused history with the returned session ID.

---

### custom_tools.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/custom_tools.py` · Called `ask_workspace` over the in-process HTTP route and from FastMCP.

**Result:** The only visible input was `question`. The prompt included the two sample floors. Both paths returned the fixture answer. The annotations included the session write and external model.

---

### elicitation.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/elicitation.py` · Ran `elicitation_client.py` against a real in-memory AgentOS MCP server in both legacy and automatic modes.

**Result:** Agents and teams accepted and rejected simulated restarts and handled three or zero replicas. The Operator was identified in the team prompts. A client without elicitation support received `PAUSED` in both modes.

---

### oauth_agno.py

**Status:** PASS (static wiring, import and missing-key checks only)

**Description:** `cookbook/05_agent_os/14_mcp/oauth_agno.py` · Checked Agno sign-in configuration and missing-key behavior.

**Result:** The factory retains `AgentOSAuth.from_env()` on the OS with its synchronous database. No registered deployment, signing key or user was used.

---

### oauth_authkit.py

**Status:** PASS (static wiring, import and missing-key checks only)

**Description:** `cookbook/05_agent_os/14_mcp/oauth_authkit.py` · Checked AuthKit configuration and missing-key behavior.

**Result:** The factory wires `AUTHKIT_DOMAIN` and `AGENTOS_URL` into `AuthKitProvider` and attaches it to the MCP server. Tenant, discovery and scope issuance were not exercised.

---

### oauth_builtin.py

**Status:** PASS (static wiring, import and missing-key checks only)

**Description:** `cookbook/05_agent_os/14_mcp/oauth_builtin.py` · Checked built-in authorization configuration and missing-key behavior.

**Result:** The factory retains `AgentOSBuiltinAuth.from_env()` and its synchronous OS database. No secret, client registration, token or consent flow was used.

---

### server_identity.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/server_identity.py` · Read the server card and issued a legacy MCP initialize request in process.

**Result:** Both reported Acme Support 1.4.0. Initialization also returned `support-agent` instructions and a transport session header. The agent call returned a completed fixture response.

---

### stateless.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/stateless.py` · Compared the legacy initialize header against the identity server and ran a follow-up.

**Result:** No `Mcp-Session-Id` header was issued. The stored conversation still supplied its earlier message when the second call reused the Agno session ID.

---

### tasks.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/tasks.py` · Ran `tasks_client.py` with a report agent and a team via FastMCP Tasks.

**Result:** Both returned task IDs, accepted and declined a simulated publication, and reached cancellation during a delayed model reply. The team’s approval named the Report Writer.

---

### tasks_durable.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/14_mcp/tasks_durable.py` · Started two application factories with a temporary SQLite run store and in-memory queue in place of PostgreSQL.

**Result:** A missing `MCP_TASKS_DB_URL` stopped configuration. The first worker accepted an agent or team job, and the second claimed it. Polling reached `input_required` and approval reached `completed`. No PostgreSQL connection or process restart was tested.

---
