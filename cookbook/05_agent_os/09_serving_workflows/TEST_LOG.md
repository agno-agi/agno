# Test Log: 09_serving_workflows

## 28 December 2026 · Keep follow-ups in one session

**PASS** Both interpreters served the release workflow on loopback and exercised HTTP, SSE and WebSocket delivery with scripted models. Checked the input form without a model key. Ran the WorkflowAgent client twice against a local app with scripted replies. The first request called both workflow steps and the follow-up saw the saved recommendation. The two turns used separate run IDs in one session. A second invocation started without the prior brief. Importing the client created no SQLite file. The regression test also checked the submitted session IDs. Live model choices remain unverified.

Offline recheck on 24 December 2026 passed in both environments. The WebSocket parser also accepted binary frames carrying both JSON and SSE messages.

### basic.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/09_serving_workflows/basic.py`. Start the local two-step workflow server.

**Result:** Development and demo served six runs each over loopback with temporary SQLite and twelve intercepted model requests per environment. Each editor received its draft. Imports left no database behind. No live OpenAI calls.

---

### run_over_api.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/09_serving_workflows/run_over_api.py`. Run once as shown or add `--stream` for server-sent events.

**Result:** Both modes ran twice per environment. Every command showed the edited note and its own saved run. Draining the stream fixed a missing history entry seen when the client stopped early. Simulated errors, cancellation and early EOF were surfaced.

---

### ws_stream.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/09_serving_workflows/ws_stream.py`. Start one workflow over WebSocket.

**Result:** Two runs per environment showed both indexed steps, the final note and a distinct run ID. Authentication required, cancellation and server errors stopped the client. The framework logged WebSocketDisconnect code 1000 after successful client closure.

---

## Earlier versions

Tested on 2026-07-24 against Agno source commit
`37496c5ccd3be632cdbb97a9111a4a09999850fb`.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in two-step workflow server on
port 7787 (via the `AGENT_OS_PORT`/`AGENT_OS_BASE_URL` environment
overrides; the checked-in default is 7777)
with the repository's direnv OpenAI credentials.

**Result:** The app started cleanly, `GET /health` returned `ok`, and
`GET /config` discovered `release-notes-workflow`. The same live server
completed the HTTP and WebSocket clients recorded below.

---

### with_workflow_agent.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the WorkflowAgent server and ran the checked-in
`--demo` client for a new brief followed by a question about that brief.

**Result:** `GET /workflows/brief-workflow-agent` reported
`workflow_agent: true`. The first HTTP run completed after the WorkflowAgent
called the deterministic two-step workflow. The second run answered
`automate one end-to-end acceptance test` from persisted workflow history
without executing the workflow again.

---

### with_input_schema.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the input-schema server and ran its checked-in
`--demo` client against health and workflow detail.

**Result:** `GET /health` returned `ok`.
`GET /workflows/research-brief-workflow` returned an `input_schema` titled
`ResearchBrief` with all four expected fields. `topic`, `focus_areas`, and
`target_audience` were required; `sources_required` retained its default.

---

### run_over_api.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the raw-httpx client against `basic.py` using OpenAI
Responses `gpt-5.5`.

**Result:** The non-streaming run
`94106bba-1d5a-4161-90dc-e600d21d5ad7` returned `COMPLETED`. The SSE run
`651ae65f-6a80-4295-92d4-4733d4775698` emitted both steps and ended with
`WorkflowCompleted`. The nested run-list route returned both new IDs in
`workflow-http-session`.

---

### ws_stream.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Connected the checked-in `websockets` client to the genuine
`/workflows/ws` route exposed by `basic.py`, sent `start-workflow`, and
consumed the live OpenAI Responses event stream.

**Result:** The server greeting reported that authentication was not required.
Run `674482f3-412f-4f71-80b8-d56e5ffa37ce` emitted indexed events through
index 105 and ended with `WorkflowCompleted`.

---

## Validation

- All five Python files imported; all three server apps constructed their
  expected workflow routes.
- Recursive pattern validation checked exactly 5 Python files with 0
  violations.
- Targeted Ruff format and check passed.
- Stale-model, emoji, fake-WebSocket, and non-PASS status scans returned no
  target hits.
- `git diff --check` passed for the lesson.

## AgentOS offline checks, 2026-12-25

Both development and demo Python ran the real in-process ASGI apps with temporary SQLite files. Network and process launches were blocked. Model responses were simulated. No live model or listening server was tested.

### with_input_schema.py

**Status:** PASS (offline)

**Description:** Inspect the workflow schema before submitting a request.

**Result:** Discovery used no model calls. It displayed three required fields and a default of 3. The workflow accepted the sample using that default and rejected a partial brief with HTTP 400.

---
