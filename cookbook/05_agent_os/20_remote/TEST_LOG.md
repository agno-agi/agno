# Test log for remote components

## 28 December 2026 · Discover the calculator without running it

**PASS** On loopback remote_agent.py --describe made one GET to /agents/assistant-agent and no model request. Verified native, authenticated, gateway and A2A requests with scripted provider responses, SQLite session counts, calculator follow-up, streaming failure and completion. Regression tests cover both ports. Simulated both peer calls twice without fixed session IDs and checked hybrid team success and missing responses. Both interpreters passed with a cached A2A SDK for the demo process. No live ADK or model service.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### servers/adk_server.py

**Status:** PASS (offline, ADK fixture)

**Description:** Loaded `cookbook/05_agent_os/20_remote/servers/adk_server.py` without Google ADK installed. Intercepted Uvicorn, the Google agent constructor and the ADK adapter.

**Result:** The A2A card advertised streaming on `http://127.0.0.1:8001`. The adapter and Uvicorn received port 8001. No live ADK or Gemini request.

---

### servers/agentos_server.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/20_remote/servers/agentos_server.py` from the repository root.

**Result:** Started the native server on a temporary loopback port with scripted agent and team models. No Google ADK or A2A server used.

---

### remote_agent.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/20_remote/remote_agent.py` from the repository root.

**Result:** Discovery, a regular run and a streamed follow-up returned an answer and a completed run ID.

---

### remote_team.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/20_remote/remote_team.py` from the repository root.

**Result:** The remote team returned a regular answer and completed its stream. Member delegation was not simulated.

---

### remote_workflow.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/20_remote/remote_workflow.py` from the repository root.

**Result:** The workflow returned its answer and completed the follow-up stream.

---

### remote_team_and_workflow.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/20_remote/remote_team_and_workflow.py` from the repository root.

**Result:** Both calls returned a run ID, session ID and response for one user.

---

## Offline checks on 2026-12-25

The development and demo interpreters ran the eight scripts below with
temporary homes, fresh SQLite databases and no real credentials. Both used
the local Agno SDK and real Uvicorn servers on randomly assigned loopback
ports. The replay substituted those ports in client URLs, intercepted model
requests at the HTTP transport and blocked outside connections. It exercised
47 local requests and 43 simulated OpenAI Responses requests per interpreter.
No model quality, live keys, Google ADK or external deployments were tested.

The native cases used each environment as installed. The optional A2A case
used SDK 1.4.1 in development. The demo environment has 0.3.26, so the demo
replay temporarily added cached SDK 1.4.1, culsans, aiologic and json-rpc
packages to the process path. Installed packages stayed unchanged.

All eight imports completed without output or working-directory changes.
For each streaming client, additional event fixtures exercised an explicit
failure, a disconnect before completion and final text without earlier chunks.

### servers/agentos_server.py

**Status:** PASS

**Description:** Start the backend in public, protected and A2A modes.

**Result:** All three started and stopped cleanly. Native calls saved five sessions for four sample users in the public run.

---

### remote_agent.py

**Status:** PASS

**Description:** Run a calculation and stream a follow-up directly and through the gateway.

**Result:** The calculator returned 391 and 392. The second provider request sequence referenced the previous answer. Both turns shared a session.

---

### remote_team_and_workflow.py

**Status:** PASS

**Description:** Delegate to a team and execute a workflow as one user.

**Result:** The remote coordinator called the researcher. The workflow used the calculator. The two session records shared a user ID.

---

### remote_auth.py

**Status:** PASS

**Description:** Authenticate metadata discovery and execution separately.

**Result:** The client stopped without a key. The secured server rejected anonymous discovery and invalid credentials before any provider call. Valid discovery and execution succeeded.

---

### native_gateway.py

**Status:** PASS

**Description:** Serve one local agent alongside four remote components.

**Result:** Configuration listed all five IDs. The gateway forwarded two assistant requests and served the local agent without forwarding it.

---

### remote_team.py

**Status:** PASS

**Description:** Stream the coordinator’s answer in both public and secured modes.

**Result:** The researcher received delegated work. The client printed each answer once and reached team completion.

---

### remote_workflow.py

**Status:** PASS

**Description:** Pass structured input and stream the answer step with and without authorization.

**Result:** The SDK received the Q4 sales figures. The calculator returned 60 on the second turn and the workflow completed.

---

### a2a_components.py

**Status:** PASS

**Description:** Discover and run one agent, team and workflow over A2A.

**Result:** All three Agent Card reads and all three message requests succeeded with the A2A 1.x setup above.

---

## Earlier live runs on previous versions

Tested live on 2026-07-24 against Agno source commit
`a7ffb023da5f99a1c43fe28a181e379d855831ba`.

Every Agno process loaded source from the earlier worktree.
Provider credentials were loaded with `direnv exec .`; no credential values
were recorded. The shared demo environment was not modified. The Google ADK
server ran in an isolated `uv` environment that resolved `google-adk==2.5.0`,
`a2a-sdk==0.3.26`, and `uvicorn==0.51.0`.

`servers/a2a_server.py` and `remote_as_team_member.py` were run again live
on 2026-10-10 and on 2026-10-30 for the move to A2A v1.0, with the worktree's
development environment (`a2a-sdk==1.2.2`). The entries that use the Google
ADK server (`servers/adk_server.py`, `remote_via_a2a.py` and
`gateway.py`) keep their earlier record: no Google API key was available on
2026-10-10.

### servers/agentos_server.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the native AgentOS backend on port 7780 with two
Agents, one Team, one Workflow, and SQLite persistence. Restarted the same
server with `OS_SECURITY_KEY` for the authenticated example.

**Result:** Public `GET /health` returned `ok`; `GET /config` exposed
`assistant-agent`, `researcher-agent`, `research-team`, and `qa-workflow`.
After the secured restart, anonymous config and run requests returned HTTP 401
and an authorized config request returned HTTP 200.

---

### servers/a2a_server.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the Agno A2A backend on port 7781 and exercised it
through a direct A2A request and `remote_as_team_member.py`.

**Result:** On 2026-10-30, `GET /health` returned `ok`. The entity-scoped Agent
card returned `A2A Assistant`, version `1.0.0`, the endpoint
`http://127.0.0.1:7781/a2a/agents/a2a-assistant` under protocol versions 1.0
and 0.3, and `capabilities.streaming=true`. A direct `A2AClient` calculator
request (task `105e876e-a782-404e-8113-73bc8dc74603`) completed and returned
42, and the server answered as the A2A member of `remote_as_team_member.py`.

---

### servers/adk_server.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the Google ADK A2A JSON-RPC backend on port 8001 in an
isolated `uv` environment and exercised it through direct and gateway requests.

**Result:** `GET /.well-known/agent-card.json` returned `facts_agent`, the root
RPC URL, and `capabilities.streaming=true`. JSON-RPC requests returned complete
facts about Saturn and Jupiter. Google ADK emitted its expected experimental
A2A-adapter warnings.

---

### remote_agent.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran one complete native `RemoteAgent` request and one typed
HTTP stream against the port 7780 backend.

**Result:** Run `2c2713c5-d7fb-48cf-9fe5-ed8d22bab167` returned 391. Streamed
run `97e89371-2846-44c1-b839-079cf0f85a01` emitted start, content, and
completion events and returned 42.

---

### remote_team_and_workflow.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran a native `RemoteTeam` and `RemoteWorkflow` against the
port 7780 backend.

**Result:** Team run `7cd5aa69-8fd4-4eff-871b-f3cc9b0483a2` explained the
Agent/Workflow distinction. Workflow run
`eee0c5a8-23b0-41ad-a5bb-bed5f2acc8fe` used the calculator and returned 12.

---

### remote_via_a2a.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Read the Agno REST Agent card, then ran Agno A2A REST and
Google ADK JSON-RPC `RemoteAgent` calls.

**Result:** Card-derived config identified `a2a-assistant`. Agno REST run
`818c6221-8e0d-4dda-b3ea-0b9615c5d6b5` returned 42. Google ADK JSON-RPC run
`592ef382-5616-4446-93cc-26658992c7da` returned a complete Saturn fact.

---

### remote_as_team_member.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran one local Team with native AgentOS and A2A
`RemoteAgent` members in broadcast mode.

**Result:** On 2026-10-30, team run `750451fd-6da4-4792-8599-c38eaad9eb95`
retained exactly two member responses, synthesized their answers, and returned
96.

---

### gateway.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the gateway on port 7777 after all three upstreams
were ready, checked discovery, and sent one non-streaming HTTP run to every
registered entity type.

**Result:** `GET /config` exposed four Agents (`gateway-agent`,
`assistant-agent`, `a2a-assistant`, and `facts_agent`), Team `research-team`,
and Workflow `qa-workflow`. All six requests returned complete content:
the local Agent identified itself, the native Agent returned 63, Agno A2A
returned 21, Google ADK returned a Jupiter fact, the Team explained one
Agent/Team difference, and the Workflow returned 9. Local, native AgentOS,
Team, and Workflow responses reported `COMPLETED`. The two A2A-backed responses
returned complete content with status `RUNNING`, matching the current A2A
status-mapping boundary; remote run polling and listing returned HTTP 400 as
documented.

---

### remote_auth.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Passed the secured backend's development key through
`RemoteAgent.arun(auth_token=...)`.

**Result:** Authenticated run `ef0a6ce6-5ec7-4ba4-ae7e-1ef07d43b922`
completed and confirmed receipt of the request. The anonymous control request
returned HTTP 401.

---

## Validation

- All nine Python targets passed worktree-pinned compilation and targeted Ruff
  format/check.
- Recursive inventory and pattern validation checked exactly nine Python files
  with zero violations.
- Focused remote-component unit tests passed: three tests in
  `libs/agno/tests/unit/team/test_remote_team.py`.
- The three upstream readiness contracts, four direct clients, six-entity
  gateway matrix, and secured restart were executed live.
- All four listeners on ports 7777, 7780, 7781, and 8001 were stopped after the
  run.
- The assigned legacy `remote/` tree and remaining `client_a2a/servers/` files
  were removed.
- `git diff --check` passed for the rewritten and deleted paths.

## Offline verification, 2026-12-24

The checks used in-process HTTP transports and local fixtures. No remote server or model was contacted. The focused remote team unit suite passed all 15 tests with one upstream tracing deprecation warning.

### servers/agentos_server.py

**Status:** PASS (offline)

**Description:** Constructed the native upstream with temporary SQLite.

**Result:** Gateway discovery read its configuration in process.

---

### servers/a2a_server.py

**Status:** PASS (offline)

**Description:** Constructed the A2A upstream with temporary SQLite.

**Result:** Its agent card was available to gateway discovery in process.

---

### servers/adk_server.py

**Status:** PASS (offline)

**Description:** Used the installed A2A card types with a stand-in for the optional Google ADK package.

**Result:** Both the JSON-RPC endpoint and app selected port 8001. The ADK runtime was not installed.

---

### remote_via_a2a.py

**Status:** PASS (offline)

**Description:** Read two cards with local transports and supplied simulated run outputs.

**Result:** Both peer identities and replies appeared.

---

### remote_as_team_member.py

**Status:** PASS (offline)

**Description:** Built the hybrid team against local discovery and simulated its run output.

**Result:** The example printed both member IDs and rejected a response with no members.

---

### gateway.py

**Status:** PASS (offline)

**Description:** Imported before providing any upstreams and then called the factory against simulated discovery.

**Result:** The gateway registered four agents, one team and one workflow.

---

## Authenticated reference clients on 25 December 2026

Both interpreters ran these scripts against [agentos_server.py](servers/agentos_server.py) on temporary loopback ports. The checks used disposable SQLite data, blocked outside connections and intercepted Responses requests before dispatch. Each missing key stopped locally. A wrong key returned HTTP 401 before any model call.

### [remote_auth.py](remote_auth.py)

**Status:** PASS with simulated model responses

**Result:** Metadata and the arithmetic run each sent the authorization header. The response included a run ID and session ID.

### [remote_team.py](remote_team.py)

**Status:** PASS with simulated model responses

**Result:** With `--auth`, the client discovered the research team and received the coordinator's initial and streamed answers. The team delegated to its researcher.

### [remote_workflow.py](remote_workflow.py)

**Status:** PASS with simulated model responses

**Result:** With `--auth`, the client passed a structured report, reused the session and received a streamed follow-up. The request fixtures invoked the calculator. These checks demonstrate transport and event handling, not live model quality.
