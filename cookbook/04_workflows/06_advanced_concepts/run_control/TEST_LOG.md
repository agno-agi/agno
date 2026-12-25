# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/run_control

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### cancel_run.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/run_control/cancel_run.py` from the repository root.

**Result:** With no flags and with --thread, the workflow cancelled after the outline. With --continue, the draft ran. All three runs used local steps.

---

## 24 December 2026 · Workflow guide checks

Development and demo Python both ran the scripts from isolated temporary directories. Imports ran without keys. Model calls, where needed, used local responses with network access blocked.

### [cancel_run.py](cancel_run.py)

**PASS** · Main thread and worker requests prevented drafting. The control run finished.

### [executor_events.py](executor_events.py)

**PASS** · Only the expanded stream included content events.

### [event_storage.py](event_storage.py)

**PASS** · Step starts appeared live and were absent from the saved events.

---

## 2026-12-24 — Remote workflow client

**Status:** PASS offline in both environments.

Replayed `python cookbook/04_workflows/06_advanced_concepts/run_control/remote_workflow.py` with the app from `cookbook/05_agent_os/20_remote/servers/agentos_server.py`, temporary storage and simulated OpenAI responses. Both POST requests reached `/workflows/qa-workflow/runs` over an in-process ASGI transport. The original client printed the streamed answer four times. The updated client prints the answer once. A simulated failure on the first result raised `RunStatusError` before the client could send a second request. No socket, live model or external server was used.

## 2026-12-24 — Offline verification

**Status:** PASS in both development and demo environments.

The commands below identify the runs replayed from the repository root. Each script was imported without credentials and run with temporary state and outbound connections blocked. OpenAI responses and interactive input were simulated. Agno executed the workflows, steps and tools. No paid calls were made. Model quality and live service access remain unverified.

| Replayed command | Observed result |
| --- | --- |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/cancel_run.py`<br>`python cookbook/04_workflows/06_advanced_concepts/run_control/cancel_run.py --continue` | PASS. The default run emitted cancellation and never drafted. The alternate run printed the draft. |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/deep_copy.py` | PASS. The copied workflow addressed all employees. The original retained its owner, developer audience and step name. |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/workflow_serialization.py` | PASS. Saved version 1 under the draft label and reloaded Research and Write. The temporary database directory was gone on return. |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/event_storage.py` | PASS. Parallel start, step start and content events appeared live and were omitted from storage. Completion events remained available. |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/executor_events.py`<br>`python cookbook/04_workflows/06_advanced_concepts/run_control/executor_events.py --include-agent` | PASS. Only the enabled stream contained RunContent. Both included RunCompleted and StepCompleted. |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/metrics.py` | PASS. The workflow reported overall duration and both step totals, each matching the fixture's 14 tokens. |
| `python cookbook/04_workflows/06_advanced_concepts/run_control/workflow_cli.py` | PASS. The non-interactive branch submitted one prompt. A simulated terminal accepted a custom starter and another request before exiting. |

## Earlier runs

Generated: 2026-02-08 16:39:09

### cancel_run.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Workflow cancellation example completed

---

### deep_copy.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. First Step: Draft Outline Copy

---

### event_storage.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new sync OpenAI client for model gpt-5.2

---

### executor_events.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. DEBUG Marked run 544da40f-5099-4686-a1fe-b9dcd4e537c6 as RunStatus.completed

---

### metrics.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new sync OpenAI client for model gpt-5.6-luna

---

### remote_workflow.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Error: Failed to connect to remote server at http://localhost:7777

---

### workflow_cli.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. ┃ • Add observability and safety: logs/metrics, error handling, retries, ┃

---

### workflow_serialization.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ERROR Error saving workflow: Label 'serialization-demo' already exists for

---
