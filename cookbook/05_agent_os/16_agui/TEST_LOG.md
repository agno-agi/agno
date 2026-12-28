# Test Log: 16_agui

## 28 December 2026 · Document input and reasoning events

**PASS** In both environments agent_with_media.py and reasoning_agent.py refused missing credentials before startup, selected loopback, served status and rejected malformed requests. Posted the guide's example to each real ASGI router with a scripted agent stream. The document reached the agent as text/plain bytes containing Raven 52. The reasoning stream emitted start and end events before the answer. No hosted Gemini or OpenAI request, browser or frontend build.

Tested on 2026-07-24 against Agno source commit
`a463d3be3563d30d11d32d4f0f9dc23ccefdb4d2`.

The OpenUI addition was tested on 2026-08-18 against Agno source commit
`32e5fb9c2203fa98de19ca72750133a57a075899`.

Each checked-in server was first booted on its default port 7777. The sweep
asserted `GET /health`, `GET /config`, every mounted AG-UI status route, and a
clean shutdown. Capability-specific POST tests then used
`AGENT_OS_PORT=8877` so they could run independently of concurrent phase work;
the checked-in examples retain the required default port.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Booted the minimal AG-UI server, checked `/health`, `/config`,
and `/status`, then sent a real `RunAgentInput` to `POST /agui`.

**Result:** Health returned `ok`; config returned OS `agui-basic-os`, agent
`agui-assistant`, and one AG-UI interface at the empty prefix. The SSE stream
started with `RUN_STARTED`, ended with `RUN_FINISHED`, and produced the text
`AG-UI stream verified`.

---

### agent_with_tools.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Exercised one Python backend tool and one client-supplied
frontend tool, including the external-execution resume round trip.

**Result:** Health and `/tools/status` passed; config returned
`agui-tools-os` and `agui-tools-agent`. `get_weather("London")` emitted
`TOOL_CALL_START`, `TOOL_CALL_RESULT`, and a final answer. A request-scoped
`change_background` schema paused without a tool result at call
`fc_01fa1d4aa4e1af91006a62d93d320c8191bee4a9476e4a4eba`; a trailing AG-UI
tool message resumed the same thread and completed with
`Changed the background to navy.`

---

### structured_output.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Requested a lunar mystery through the structured-output
AG-UI route and parsed the streamed model response as JSON.

**Result:** Health and `/structured-output/status` passed; config returned
`agui-structured-output-os` and `agui-script-writer`. The stream completed with
the title `The Mare Tranquillitatis Silence` and exactly the schema fields
`characters`, `genre`, `setting`, `storyline`, and `title`.

---

### reasoning_agent.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Sent the bat-and-ball problem to the reasoning AG-UI route
and inspected both reasoning and answer events.

**Result:** Health and `/reasoning/status` passed; config returned
`agui-reasoning-os` and `agui-reasoning-agent`. The stream contained
`REASONING_START`, `REASONING_MESSAGE_START`, 660 characters of reasoning
content, `REASONING_MESSAGE_END`, and `REASONING_END`, followed by the correct
answer that the ball costs `$0.05`.

---

### agent_with_media.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Sent a generated 64-by-64 red PNG as an inline base64 AG-UI
image part to the live Gemini agent.

**Result:** Health and `/media/status` passed; config returned
`agui-media-os` and `agui-media-agent`. `gemini-3.5-flash` received the
186-byte image and the completed event stream answered
`The dominant color in this image is red.`

---

### shared_state.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Supplied initial recipe state and asked the agent to update it
through `update_session_state`.

**Result:** Health and `/shared-state/status` passed; config returned
`agui-shared-state-os` and `agui-recipe-agent`. The stream emitted an initial
`STATE_SNAPSHOT`, a `STATE_DELTA` after the tool result, and a final snapshot.
Delta paths included `/recipe/title`, two ingredient paths, and two instruction
paths; the final title was `Quick Tomato Soup`.

---

### human_in_the_loop.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Asked the live agent to call the backend `send_email` tool,
confirmed the paused requirement through a trailing AG-UI tool message, and
observed the continued run.

**Result:** Health and `/human-in-the-loop/status` passed; config returned
`agui-hitl-os` and `agui-email-agent`. The first stream exposed confirmation
tool call `fc_0555339da3dade57006a62d9a7a6388191a2c63cd5b0cebfd6` without
executing it. Sending `{"accepted": true}` resumed the persisted run, emitted
the tool result, and completed with the recipient `ops@example.com` and subject
`Test Alert`.

---

### research_team.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Asked the Team to delegate current AG-UI research to the
Researcher and synthesis to the Writer.

**Result:** Health and `/research-team/status` passed; config returned
`agui-research-team-os` and team `agui-research-team`. The 604-event stream
included delegation and web-search tool events, member output, source links,
and a final two-fact brief before `RUN_FINISHED`.

---

### multiple_instances.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Booted both interface mounts, checked both status routes, and
sent one request through each prefix.

**Result:** Health passed; config returned `agui-multiple-os`, agents
`agui-chat-agent` and `agui-analyst-agent`, and AG-UI routes `/chat` and
`/analyst`. Both status routes returned `available`. `/chat/agui` returned a
one-sentence API definition, while `/analyst/agui` returned three labeled
points, and both streams closed with `RUN_FINISHED`.

---

### openui/server.py and frontend

**Status:** PASS

**Test mode:** LIVE and AUTOMATED

**Description:** Booted the OpenUI AgentOS server and React client, sent live
chart, follow-up, validated-form, form-submission, and backend-tool requests,
then ran the frontend parser, request-contract, type, and production-build
checks.

**Result:** `/status` returned `available`. The chart response contained Q1
120, Q2 180, Q3 150, and Q4 240 plus exactly two `FollowUpItem` values. One
follow-up produced one new AG-UI run. The form contained three required fields
and one primary `@ToAssistant` action; a valid submission acknowledged
`Aurora-731`, team size `7`, and `Prioritize accessibility and charts`. The
stored-revenue request emitted `TOOL_CALL_START`, `TOOL_CALL_RESULT`, and a
renderable chart. A regression test also covers Agno's empty tool-parent text
envelope followed by a fast tool result. Five frontend contract tests,
TypeScript compilation, and the Vite production build passed.

---

## Validation

- All 9 standalone files booted, exposed their expected `/status` route, and
  shut down cleanly.
- All 9 files completed a real capability-specific AG-UI POST flow.
- Recursive pattern validation checked exactly 9 Python files with 0
  violations.
- Targeted Ruff format and check passed.
- Python compilation, banned-model, stale-route, scope, Unicode/emoji,
  non-PASS status, and `git diff --check` gates passed.
- The legacy `cookbook/05_agent_os/interfaces/agui/` implementation was fully
  consumed or deleted; no listener or generated bytecode was left behind.
- The OpenUI server passed Python compilation, import, Ruff format, and Ruff
  check. Its frontend passed five tests, TypeScript compilation, and a
  production build.
- Repository-wide Ruff, agnoctl mypy, and cookbook pattern checks passed. The
  core Agno mypy step reported 27 existing errors in six files outside this
  integration's diff.

### reasoning_agent.py

**Status:** PASS

**Description:** Moved the reasoning model off `o3-mini`, which OpenAI shut down on 2026-10-23 (404), to its listed replacement `gpt-5.6-sol`. Served with `agent_os.serve` and called over HTTP on `POST /reasoning/agui`.

**Result:** HTTP 200 with `REASONING_START`, 21 `REASONING_MESSAGE_CONTENT` events, `REASONING_END` and the text answer.

---

## Offline verification, 2026-12-24

Used the development and demo interpreters. The checks intercepted server startup and blocked outbound connections.

### reasoning_agent.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/16_agui/reasoning_agent.py`

**Description:** Checked the dedicated reasoning model configuration and /reasoning/status, then posted an AG-UI request with synthetic run events.

**Result:** The stream included reasoning start, message content, reasoning end, answer text and run completion. Live provider event behavior remains untested.

---

## 2026-12-25 · Offline app factory checks

Dev and demo Python 3.12 imported each example without credentials or
optional provider SDKs, output or filesystem writes. Direct entry points
were exercised with Uvicorn intercepted to verify the loopback address,
port 7777 and factory mode. Requests used the actual app in process with
outbound networking blocked.

The AG-UI probes sent synthetic requests through the in-process app with
a scripted model. Each server returned its status and rejected an incomplete
request. Checked the event stream and final SQLite run status. No live
inference, search, mail delivery or browser was used. The five AG-UI test
modules passed in dev. Demo skipped four tests for list-valued tool replies
with ag-ui-protocol 0.1.21. A separate run with the cached 1.0.0 package
passed all 28 HITL cases in both environments.

### agent_with_tools.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/16_agui/agent_with_tools.py`

**Result:** The weather tool returned the Tokyo sample. A separate browser tool paused, persisted and resumed with a matching tool call ID.

### human_in_the_loop.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/16_agui/human_in_the_loop.py`

**Result:** The simulation ran after explicit acceptance and was rejected for false or an unstructured yes.

### openui/server.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/16_agui/openui/server.py`

**Result:** Missing and empty prompts failed at startup. A temporary prompt and model override were honored. The sample revenue call returned Q4 revenue of 240 thousand USD. No React build or rendering check.

### research_team.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/16_agui/research_team.py`

**Result:** The coordinator delegated to both members and received findings and draft text before completing the stream.

### shared_state.py

**Status:** PASS (offline)

**Example command:** `.venvs/demo/bin/python cookbook/05_agent_os/16_agui/shared_state.py`

**Result:** The real state tool updated the recipe and emitted a delta between snapshots. The final snapshot contained the updated recipe.

---

## AgentOS offline checks, 2026-12-25

Both development and demo Python ran the real in-process ASGI apps with temporary SQLite files. Network and process launches were blocked. Model responses were simulated. No live model or listening server was tested.

### basic.py

**Status:** PASS (offline)

**Description:** Inspect the default status and AG-UI stream.

**Result:** A valid request yielded start, text and finish events. A malformed request returned HTTP 422.

---

### multiple_instances.py

**Status:** PASS (offline)

**Description:** Compare two independent AG-UI prefixes.

**Result:** Each status route responded. Chat and analyst streams used distinct instructions and returned complete event sequences. Both rejected malformed requests.

---

### structured_output.py

**Status:** PASS (offline)

**Description:** Validate a complete AG-UI pitch.

**Result:** The streamed deltas reconstructed a valid MoviePitch matching the fixture. A malformed request returned HTTP 422.

---
