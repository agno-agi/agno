# Python client test log

Tested live on 2026-07-24 from the pinned Agno source worktree with
`.venvs/demo/bin/python` and the repository's `direnv` environment. The live
suite covered model responses, streaming tool events, embeddings, evaluations,
and central Bearer authentication.

### `_server.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the shared server on port 7778, exercised its health
and configuration endpoints, and then terminated it cleanly.

**Observed:** `GET /health` returned HTTP 200 with `status: ok`. `GET /config`
identified `python-client-demo` and listed agent `assistant`, team
`research-team`, and workflow `qa-workflow`; `GET /eval-suites` listed the
`assistant-quality` suite. OpenAPI contained the agent-run, session, memory,
knowledge-content, knowledge-search, and evaluation routes.

---

### `01_connect.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the client against the live server with no central auth.

**Observed:** Both `get_config()` and `aget_config()` connected successfully
and printed the same agent, team, and workflow IDs.

---

### `02_run_and_stream.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran one complete response and one typed event stream against
the live `assistant` agent.

**Observed:** The non-streaming calculator run returned `391`. The stream
emitted `RunStarted`, `ToolCallStarted`, `ToolCallCompleted`, content, and
`RunCompleted` events, and the calculator returned `42`.

---

### `03_sessions_and_memory.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the full session lifecycle and memory CRUD example,
including a model-backed run inside the created session.

**Observed:** The client created one session and one run, listed and read the
session, renamed it, created/read/updated a memory, and deleted both the memory
and session during cleanup.

---

### `04_knowledge.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the full upload, status polling, list, search, and delete
lifecycle against the live knowledge base.

**Observed:** The upload moved from `processing` to `completed`, the collection
contained one item, and search returned the uploaded AgentOS sentence as its
single result. The content item was deleted successfully.

---

### `05_evals.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran accuracy and tool-call reliability evaluations, then
listed and fetched their stored results, then listed, fetched and ran the
registered eval suite (a tag subset, in the background, and cancelled in the
background) and ran cases posted in the request.

**Observed:** The accuracy evaluation scored `10`. The reliability evaluation
reported `PASSED` with `multiply` in both its passed tool calls and passed
argument checks. The API listed two stored evaluations and fetched both by ID.
`list_eval_suites` returned the `assistant-quality` suite with 2 cases; the
`smoke` tag run passed 1 of 1; the background run returned RUNNING and was
polled to PASS 2 of 2; the cancelled background run was polled to CANCELLED;
the posted case passed 1 of 1.

---

### `06_auth.py`

**Status:** PASS

**Test mode:** LIVE

**Description:** Restarted `_server.py` with a temporary `OS_SECURITY_KEY` and
ran the authenticated configuration and model calls.

**Observed:** The unauthenticated request returned HTTP 401. Passing
`headers={"Authorization": "Bearer <key>"}` to `aget_config()` returned
`python-client-demo`, and the authenticated agent run returned a successful
one-sentence confirmation.

---

### 06_auth.py

**Status:** PASS

**Description:** Ran the authenticated client against the local cookbook server over ASGI with an offline model.

**Result:** Configuration discovery and the agent run used the same client-level Bearer header.

---

### 07_background_agent.py

**Status:** PASS

**Description:** Checked readiness and ran the agent with `background=Wait(timeout=300)` against the local cookbook server with an offline model.

**Result:** The run completed, passed the status check and printed the model response.

---

### 08_background_team.py

**Status:** PASS

**Description:** Submitted a background team run on the local cookbook server with an offline model.

**Result:** A second client retrieved the run by its IDs, waited and printed the answer.

---

### 09_background_workflow.py

**Status:** PASS

**Description:** Ran the workflow with `background=Wait(timeout=2400)` over ASGI with an offline model and inspected the step results.

**Result:** No failed steps were reported. The status check passed and the example printed the answer.

---

## Offline verification, 2026-12-24

The checks used temporary SQLite, an in-process AgentOS app, a scripted local model and a stub for Chroma collection creation. They made no external requests.

### _server.py

**Status:** PASS (offline)

**Description:** Imported the factory and built public and protected apps.

**Result:** Both served the client through ASGI. No listener opened. Embeddings and persistent Chroma storage were outside the test.

---

### 03_sessions_and_memory.py

**Status:** PASS (offline)

**Description:** Ran the full client twice against SQLite.

**Result:** Each run printed one preview and one history entry, updated the memory and left the session and memory lists empty.

---

### 05_evals.py

**Status:** PASS (offline)

**Description:** Simulated client responses for individual evaluations, suites and cancellation.

**Result:** Checked the final poll at the limit, a timeout, a cancelled run and an already completed run. No model was evaluated.

---

### 06_auth.py

**Status:** PASS (offline)

**Description:** Exercised missing configuration, an unauthenticated request and the authenticated SDK.

**Result:** A missing key stopped the script. The secured server returned 401 without a header. The authenticated client read the configuration and completed a run.

---

### 08_background_team.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/03_python_client/08_background_team.py` in both environments through the in-process app from `_server.py` with temporary SQLite and Chroma storage and simulated model replies.

**Result:** The default run and submit-only run each returned HTTP 202. Resuming by ID retrieved the result without submitting another run. Separate HTTP fixtures checked invalid tickets and failed runs. No live server or provider traffic.

---
