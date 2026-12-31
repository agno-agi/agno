# Test Log: 30_background_tasks

## 28 December 2026 · Queue a job and continue the same run

**PASS** Replayed all seven examples with scripted models, temporary SQLite, an in-memory queue and simulated Redis where needed. The first two workers stopped on missing settings. Checked PENDING and completion, paused the simulated deletion, ran the documented decision snippet and verified the same job reached COMPLETED with the tool result. Rejected an unexpected directory and a non-paused run. Checked ordering, edits, cancellation, evals, replay and checkpoint recovery. No external job, Redis service or real PostgreSQL durability test.

## Offline checks, 2026-12-25

Development and demo Python both passed. Imports were silent with optional SDKs hidden. Direct launches reached loopback app factories with Uvicorn intercepted. All checks ran in temporary directories with networking blocked. No live services or model calls.

### resume_from_checkpoint.py

**Status:** PASS

**Description:** Simulated worker loss with two in-memory workers, a scripted model and a controlled wait inside the invoice tool.

**Result:** Creation ran once. Delivery started twice and finished once. Attempt two completed. An empty DATABASE_URL failed startup. No actual process interruption, PostgreSQL queue or billing.

---

## Earlier checks

### durable_queue.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/30_background_tasks/durable_queue.py`. Submitted a background request over loopback to an isolated PostgreSQL 18.1 queue with a simulated model response. Started a fresh AgentOS instance against the same database.

**Result:** HTTP 202 returned the run and session IDs. Both instances retrieved the completed answer. `/queue/stats` counted one completed job and the second app made no new model request. Passed in development and demo environments. This checks persistence after completion. Worker failure during execution remains untested.

---

### durable_continue.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Twice per environment, intercepted server startup and checked the durable queue, dedicated database URL, loopback address and continuation route. Ran the agent with in-memory storage and simulated Responses calls.

**Result:** The agent paused for confirmation, resumed with the original ID and returned the simulation result without changing files. OpenAPI emitted the existing duplicate get_config warning. No server, live queue, PostgreSQL or model service was used. Earlier runs below refer to previous versions.

### background_evals_example.py

**Status:** PENDING

**Description:** Example: Per-Hook Background Control with AgentAsJudgeEval in AgentOS.

---

### background_hooks_decorator.py

**Status:** PENDING

**Description:** Example: Using Background Post-Hooks in AgentOS.

---

### background_hooks_example.py

**Status:** PENDING

**Description:** Example: Using Background Post-Hooks in AgentOS.

---

### background_hooks_team.py

**Status:** PENDING

**Description:** Example: Background Hooks with Teams in AgentOS.

---

### background_hooks_workflow.py

**Status:** PENDING

**Description:** Example: Background Hooks with Workflows in AgentOS.

---

### background_output_evaluation.py

**Status:** PENDING

**Description:** Example: Background Output Evaluation with Agent-as-Judge.

---

### evals_demo.py

**Status:** PENDING

**Description:** Simple example creating a session and using the AgentOS with a SessionApp to expose it.

---

### redis_event_stream.py

**Status:** NOT RUN (compile-checked)
**Tier:** untagged
**Description:** AgentOS configured via queue=QueueConfig(max_concurrency=16, redis=URL), which wires RedisEventStream + RedisRunCancellationManager from shared clients, plus RedisDb storage on the same Redis, enabling cross-replica background streaming resume (start a run on one replica, hit /resume on another). Serve-style example; requires a running Redis and multiple replicas to demonstrate. The underlying event stream behavior is covered by unit tests (libs/agno/tests/unit/os/test_event_streams_redis.py) and the library-level cookbook cookbook/02_agents/13_advanced/background/redis_event_stream_resume.py.
**Result:** Compile check passed; full run requires Redis and a multi-replica setup.

---

### durable_queue.py

**Status:** PASS (live end-to-end, real Postgres; streaming verified 2026-07-24)
**Tier:** untagged
**Description:** AgentOS with QueueConfig(durable=True) smoke-tested over HTTP against pgvector Postgres with real OpenAI calls: submit (202 with PENDING, row committed), duplicate submit with the same Idempotency-Key returned the SAME run_id, poll reached COMPLETED with content, /queue/stats and /queue/jobs/{id} returned correct counts and job state (attempt 1, key recorded). Incidental durability proof: two jobs accepted by an earlier server process (which then died) were recovered and executed by the next server's worker - accepted-then-crashed runs completed after restart.
**Result:** PASS end to end.
**Streaming (durable-streaming PR):** submitted stream=true through the queue: SSE response tailed events produced by the WORKER's claimed execution (queue stats showed the job running during the stream). Client disconnected mid-stream; run completed anyway (queue row completed, attempt 1, full output persisted) - the complete-output-guaranteed / live-view-best-effort contract demonstrated live. Also caught and fixed a real bug during testing: the sync PostgresDb queue methods were awaited directly (resolve_queue_store now wraps sync stores in an awaitable thread adapter).
**Description:** AgentOS with QueueConfig(durable=True) smoke-tested over HTTP against pgvector Postgres with real OpenAI calls: submit (202 with PENDING, row committed), duplicate submit with the same Idempotency-Key returned the SAME run_id, poll reached COMPLETED with content, /queue/stats and /queue/jobs/{id} returned correct counts and job state (attempt 1, key recorded). Incidental durability proof: two jobs accepted by an earlier server process (which then died) were recovered and executed by the next server's worker - accepted-then-crashed runs completed after restart.
**Result:** PASS end to end. Also caught and fixed a real bug during testing: the sync PostgresDb queue methods were awaited directly (resolve_queue_store now wraps sync stores in an awaitable thread adapter).

---


### durable_continue.py

**Status:** PASS (live end-to-end, real Postgres + OpenAI, 2026-08-02)
**Tier:** untagged
**Description:** Durable HITL continuation legs: background submit paused on a requires_confirmation tool (run row PAUSED, queue ticket paused on the same row); continue with background=true returned 202 PENDING after CAS-flipping the ticket back to queued with the confirmations merged into its payload; the worker's continuation leg executed the confirmed tool and the run reached COMPLETED with the tool's output ("Deleted temp files in /tmp/scratch"), ticket on attempt 2. The wider matrix (re-pause cycles with payload replacement, double-click attach/settling, kill-worker-mid-continue -> sweep -> requeue re-drive, cancel-while-paused blocking continue) is covered by the two-replica live smoke recorded in the PR and by unit + PG integration tests.
**Result:** PASS end to end.

---

### durable_queue.py

**Status:** PASS

**Description:** Started the example under FastAPI TestClient using the demo
virtual environment and a disposable PostgreSQL database. Verified `/health`,
creation of `ai.agno_jobs` before the first enqueue, and a strict lookup with no
ticket. Captured concise startup logs and clean worker shutdown.

**Result:** Startup and queue provisioning passed. No model calls, recovery
scenario, or live streaming exercise was performed in this smoke check.

---

### queue_per_session.py

**Status:** PASS (2026-10-13, cookbook run as written with gpt-5.6-luna against local Postgres on localhost:5532; an earlier 2026-10-12 pass used a 2-second offline fake model in a scratch harness)

**Description:** Started the cookbook app and submitted its two documented messages to one session back to back, plus one run to another session, then polled all three every 300 ms. Also exercised, through a scratch harness with the same QueueConfig on both the Postgres and the Redis queue store: a run paused for tool confirmation holding its session (the next run polled PENDING with waiting_on naming the paused run while another session completed), continue releasing it in order, cancel of a paused head releasing the next run, and queue_per_session=False restoring concurrent same-session execution with no waiting_on. /config reported queue {durable: true, queue_per_session: true}. The second same-session run stayed PENDING with waiting_on naming the first run while the first was RUNNING; the other session's run went RUNNING alongside the first; the second run went RUNNING only after the first COMPLETED, and all three completed.

**Result:** PASS. One run per session in acceptance order (the second answer named the city the first run chose), concurrency across sessions, waiting_on on the poll, paused-head hold with continue and cancel, and /config discovery behave as the docstring describes on both stores.

---

### edit_queued_run.py

**Status:** PASS (2026-12-08, cookbook app as written with gpt-5.6-luna, DATABASE_URL pointed at a disposable database on local Postgres localhost:5532)

**Description:** Started the app and sent three messages to one session back to back. While the first ran, the second polled PENDING with waiting_on naming the first. Edited the second through POST /agents/editable-agent/runs/{run_id}/edit, deleted the third through the cancel route, then edited a second queued message in another session through AgentOSClient.edit_queued_agent_run.

**Result:** PASS. The edit answered 200 with the same run_id and PENDING, and the poll showed the new input while the run still waited. The run then executed in its original place and answered in Spanish (the edited request), not French. The deleted message read CANCELLED with cancellation_stage PENDING and never ran. Editing the run after it completed answered 409. The client-edited message answered "blue" (the edited request).

---

### resume_from_checkpoint.py

**Status:** PASS (2026-11-30, cookbook app run with gpt-5.6-luna against a disposable database on the local Postgres at localhost:5532)

**Description:** Started the cookbook app, submitted "Bill Acme Corp" as a background run, waited for "send_invoice started" in the server output, and killed the server with SIGKILL. Started the app again and polled the run. The app was served with uvicorn on another port, because 7777 was taken.

**Result:** PASS. The second server logged "resumes its run from the checkpoint at message 4" and the run reached COMPLETED 45 seconds after the kill, under the same run_id, with the ticket completed on attempt 2 of 2. "create_invoice ran" appeared once in the output. "send_invoice started" appeared twice, as the docstring says: it was the step in flight. The run's messages hold one result for each tool.

---

### durable_queue_eval_suite.py

**Status:** PASS (2026-11-27, cookbook run as written with gpt-5.5 against a private Postgres database)

**Description:** Started the cookbook app and followed its "Try it" steps 1 to 6: started `math-quality` with ?background=true, polled GET /eval-runs/{id}, read the ticket on GET /queue/jobs/{id} and /queue/stats, resubmitted twice with one Idempotency-Key, deleted a background run with DELETE /eval-runs, and killed the server with kill -9 mid-run (max_attempts=1 as written), then restarted it.

**Result:** PASS. The POST answered 202 with the run RUNNING; the poll ended PASS; the ticket was job_type eval_suite, completed at attempt 1; the two Idempotency-Key submissions returned the same eval run; the deleted run's ticket was cancelled and its GET answered 404; the killed run was not run again, and after the restart the sweeper marked it ERROR "Worker lost and attempt budget exhausted" with a failed ticket.

---

## Offline verification, 2026-12-24

Used the development and demo interpreters. The checks intercepted server startup and blocked outbound connections.

### durable_queue.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/30_background_tasks/durable_queue.py`

**Description:** Built the server with a test DATABASE_URL and inspected configuration and OpenAPI without connecting to Postgres. Ran seven queue startup tests.

**Result:** The durable agent and both queue routes were present. The worker allows one attempt by default. Startup tests passed. Actual Postgres job recovery, Redis and provider calls remain untested.

---

## Local verification, 2026-12-25

Passed in both development and demo Python with network and process launches blocked. In-process servers used real workers with the SDK in-memory queue store and temporary SQLite records, or fakeredis for stream coordination. Model responses were synthetic. PostgreSQL, real Redis and failover were not tested.

### durable_queue_eval_suite.py

**Status:** PASS (offline)

**Description:** Queue an evaluation, deduplicate, cancel by deleting a disposable run and execute a fresh suite.

**Result:** An identical idempotency key returned one ticket. Removing the temporary pending evaluation cancelled its ticket. A new worker run passed the multiply requirement and the synthetic judge check. Worker crashes and persistence were not tested.

---

### edit_queued_run.py

**Status:** PASS (offline)

**Description:** Edit and cancel pending work from one session.

**Result:** The edit preserved the run ID and changed the saved input. The late edit returned HTTP 409. The cancelled run reported PENDING as its cancellation stage and stayed out of model history.

---

### queue_per_session.py

**Status:** PASS (offline)

**Description:** Compare two requests in one session with an independent session.

**Result:** The waiting run identified its predecessor. The independent request finished first. Releasing the held request allowed the waiting one to read the previous answer.

---

### redis_event_stream.py

**Status:** PASS (offline)

**Description:** Resume indexed events and share a cancellation through simulated Redis clients.

**Result:** A real RedisEventStream wrote indexed events to fakeredis. Resuming from index 0 replayed all subsequent events without a second model call. A second cancellation manager signalled the first. No separate replica was launched.

---
