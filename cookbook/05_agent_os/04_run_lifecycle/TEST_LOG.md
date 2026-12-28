# Test Log: 04_run_lifecycle

## 28 December 2026 · Follow the saved run

**PASS** All six scripts passed with scripted models and temporary databases in development and demo. Checked background polling, cancellation and completion races, both reconnect modes, checkpoint continuation, hook timing and archive handling. The HTTP checks used loopback or the in-process test client. No provider requests.

### background_run.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/04_run_lifecycle/background_run.py`. Start the server, then run the same file with `--demo` twice.

**Result:** Both environments returned HTTP 202 and PENDING, then retrieved a completed reply over loopback. The two sessions were distinct and persisted in temporary SQLite. Checked timeout and error paths separately with synthetic responses. Model calls were intercepted.

---

### cancel_run.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/04_run_lifecycle/cancel_run.py`. Run the same two-terminal flow with an immediate and a delayed model response.

**Result:** In both environments a fast response finished before cancellation. The delayed request reached CANCELLED with cancellation stage EXECUTING. The client read the stored state instead of assuming cancellation succeeded. The timeout and saved error paths passed. No live model calls.

---

### sse_reconnect.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/04_run_lifecycle/sse_reconnect.py`. Start the server, then run the script in a second terminal with `--demo run` or `--demo continue`.

**Result:** Each mode ran twice per environment against a real loopback server with temporary SQLite and six simulated model requests. Four separate runs disconnected after event 0 and resumed at 1 without gaps. Only the Kyoto simulation ran. Ten refusal cases covered invalid tool requests, cancellation, errors and missing events. All 31 selected event and resume tests passed. Live model output remains unverified.

---

## Earlier versions

Tested on 2026-07-24 against Agno source commit
`64129408633bb3f4837b2a09a0eb087eddbed86a`.

### background_run.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in AgentOS server with its SQLite-backed
agent and ran the checked-in `--demo` client using OpenAI Responses
`gpt-5.5`.

**Result:** The create route returned HTTP 202 with `PENDING`, the nested poll
route observed `RUNNING` and `COMPLETED`, and the client printed the persisted
model result. The returned session was `background-run-session`.

---

### cancel_run.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in cancellable AgentOS server and used
the checked-in `--demo` client to submit a long OpenAI Responses `gpt-5.5`
request, cancel it, and poll its persisted state.

**Result:** The create route returned HTTP 202 with `PENDING`, the nested
cancel route returned HTTP 200, and polling observed `RUNNING` followed by
`CANCELLED`. The final live run ID was
`1fa2c79e-588c-4268-aafe-f93520c50ede`.

**Update (2026-09-22):** the poll loop now also prints the run's
`cancellation_stage` (`PENDING`, `EXECUTING` or `PAUSED`) when the API
returns one. Not re-run live for that change: no model key in the test
environment. The field's persistence is covered by unit and Postgres
integration tests.

---

### sse_reconnect.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran both checked-in raw-`httpx` clients against the live
OpenAI Responses `gpt-5.5` server: a new background SSE run and a
confirmation-paused run continued with `background=true`, `stream=true`.

**Result:** The new-run flow disconnected after `event_index=1`, received
`catch_up` and `subscribed` metadata, replayed indexed events `2..46`, and
ended at `RunCompleted`. The continue flow observed `RunPaused`, approved the
pending tool, disconnected after `RunContinued` and `ToolCallStarted`, replayed
indexed events `2..14`, and ended at `RunCompleted` after
`ToolCallCompleted`.

---

### checkpoints.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the checked-in `checkpoint="tool-batch"` agent and HTTP
client with OpenAI Responses `gpt-5.5`. The model called
`get_city_fact` for Paris and Kyoto before answering.

**Result:** The nested checkpoint endpoint returned an interior
`message_index=5` checkpoint with `RUNNING` status and a terminal
`message_index=6` boundary. Posting `continue_from=5` created a completed
sibling run with the source run ID in `forked_from_run_id` and returned the
requested Paris-only response.

---

### hooks_in_background.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran both checked-in server modes with OpenAI Responses
`gpt-5.5`. The global mode exercised plain pre- and post-hooks under
`AgentOS(run_hooks_in_background=True)`. The mixed mode ran a blocking hook,
a blocking `AgentAsJudgeEval`, a decorated background notification, and a
background `AgentAsJudgeEval`.

**Result:** Both HTTP runs returned `COMPLETED`. In mixed mode, the blocking
completeness judge finished before the run response and reported a 100% pass
rate. The response then returned while the notification and background clarity
judge continued; the clarity judge also completed with a 100% pass rate and
persisted its eval run.

---

### unpack_archives.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in unpacking AgentOS server and uploaded
`.zip` archives over HTTP to `/agents/unpack-agent/runs` using OpenAI Responses
`gpt-5.5`. Covered a DEFLATE archive holding `invoice.txt` and `notes.md`, and a
macOS Finder archive holding a single PDF alongside its `__MACOSX` entry.

**Result:** Both runs returned `COMPLETED`. The pre-hook replaced each archive
with its contents before the model call, and the agent quoted values that exist
only inside the archives (`AGNO-9193`, `4242.00 EUR`, `Acme Corp`, `ZEBRA-7`).
The Finder archive resolved its PDF and skipped the `__MACOSX` sidecar entry.
Without the pre-hook the same upload fails at the provider with an unsupported
MIME type, since no provider unpacks an archive.

---

## Validation

- `pytest cookbook/scripts/tests/test_check_cookbook_pattern.py -q`:
  `3 passed`.
- Recursive pattern validation of this lesson: exactly 5 Python files checked,
  0 violations.
- All five apps imported and built their OpenAPI documents; the expected
  nested poll, cancel, resume, checkpoint, and continue routes were present.
- Targeted Ruff checks passed.
- Stale-model, deprecated checkpoint, emoji, and old-background-folder scans
  returned no target hits.
- `git diff --check` passed.

## Offline verification, 2026-12-24

Used the development and demo interpreters. The checks intercepted server startup and blocked outbound connections.

### cancel_run.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/04_run_lifecycle/cancel_run.py`

**Description:** Submitted two background runs against the in-process API with a delayed local model and temporary SQLite. Exercised the polling timeout separately.

**Result:** Both reached CANCELLED with the EXECUTING stage. A fast local response also exercised completion before cancellation.

---

## AgentOS offline checks, 2026-12-25

Both development and demo Python ran the real in-process ASGI apps with temporary SQLite files. Network and process launches were blocked. Model responses were simulated. No live model or listening server was tested.

### checkpoints.py

**Status:** PASS (offline)

**Description:** Branch from persisted tool results.

**Result:** A two-city run produced an interior checkpoint. The client continued by message index and received a distinct run ID with both tool results available.

---

### hooks_in_background.py

**Status:** PASS (offline)

**Description:** Check actual hook timing against the final HTTP body.

**Result:** The initial global setting alone ran both hooks inline. Explicit decorators moved both after the response. Mixed mode blocked on completeness and deferred the notification and clarity check. Both synthetic judge results persisted.

---

### unpack_archives.py

**Status:** PASS (offline)

**Description:** Pass synthetic ZIP uploads through the real pre-hook.

**Result:** A text note reached the model fixture without Finder metadata. Eight invalid uploads returned error runs before model invocation, including size, entry count, duplicate, encoding and path failures.

---
