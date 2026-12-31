# Test Log -- 13_advanced

## 28 December 2026 · Manage agent execution

**PASS** In both development and demo interpreters, checked serialization, local logging, cache reuse, retry success, concurrent runs, debug output, stream events and follow-up limits with temporary storage and scripted replies. Checked all 193 Agent scripts for layout, guide links, commands and formatting. No live provider calls.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### cache_model_response.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/cache_model_response.py` from the repository root.

**Result:** Two runs produced the same reply with one model invocation and one local cache entry.

---

### retries.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/retries.py` from the repository root.

**Result:** A scripted 503 triggered one retry, followed by a successful reminder.

---

## 25 December 2026 · Offline replay in development and demo environments

Provider responses were simulated. External connections were blocked.

### cookbook/02_agents/13_advanced/agent_serialization.py

**Status:** PASS

**Description:** Recreate a release editor from a dictionary and reload a saved version from SQLite.

**Result:** Both copies retained the editor ID, model and instructions. A missing version raised an error.

---

### cookbook/02_agents/13_advanced/background/background_execution_concurrency.py

**Status:** PASS

**Description:** Queue five capital city questions and run up to two at a time.

**Result:** Two requests ran at once. All five completed. Separate cancellation and timeout cases raised errors.

---

### cookbook/02_agents/13_advanced/basic_agent_events.py

**Status:** PASS

**Description:** Stream the tool call, sample price and response for a fictional ticker.

**Result:** Both single and multiple text chunks printed in full. The stream also handled a response without tools and surfaced failures.

---

### cookbook/02_agents/13_advanced/concurrent_execution.py

**Status:** PASS

**Description:** Reuse one editor to summarize three release notes in separate sessions.

**Result:** Three requests overlapped. The replies finished in reverse order and printed in the original feature order.

---

### cookbook/02_agents/13_advanced/background/custom_cancellation_manager.py

**Status:** PASS

**Description:** Register a run, cancel it at startup and inspect the file after cleanup.

**Result:** The requested run was cancelled before any model request. The mapping cleared and the original manager was restored. Both sync and async paths preserved a cancellation sent before registration.

---

### cookbook/02_agents/13_advanced/debug.py

**Status:** PASS

**Description:** Compare agent-wide logging with debug output for a single run.

**Result:** Both calls printed a debug trace and returned a sample book club name.

---

### cookbook/02_agents/13_advanced/followup_instructions.py

**Status:** PASS

**Description:** Keep suggested questions within a documentation assistant’s scope.

**Result:** Four suggestions were capped at three. Empty suggestions produced the fallback message.

---

### custom_logging.py · 2026-12-25

**Status:** PASS offline

**Description:** Ran `python cookbook/02_agents/13_advanced/custom_logging.py` in fresh temporary directories with both development and demo Python.

**Result:** The file contained one INFO and one WARNING line. Only the warning reached standard error. No model or network access was needed.


## 25 December 2026 · Offline usage checks

Development and demo interpreters imported the scripts without credentials, output or local files. Runs used isolated state and simulated OpenAI responses with network access blocked. No live provider behavior was tested.

### background_execution_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/metrics/background_execution_metrics.py` from the repository root.

**Result:** The local quote reached the response request. The saved run and session each reported 36 tokens. An error, a cancelled run and an exhausted 60-poll timeout were distinct.

---

### multi_model_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/metrics/multi_model_metrics.py` from the repository root.

**Result:** Two fresh runs each saved one preference. The reply used 18 tokens and the memory manager 36, for a run total of 54. An auxiliary request failure printed missing usage. A reply failure raised.

---

### session_summary_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/metrics/session_summary_metrics.py` from the repository root.

**Result:** Each of two turns used 18 reply and 18 summary tokens. Session totals grew from 36 to 72. The first summary reached the second request. A failed summary call printed missing usage and a failed reply raised.

---

### streaming_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/metrics/streaming_metrics.py` from the repository root.

**Result:** The text arrived before the final 18-token total and timing fields. A simulated failed request raised without printing success metrics.

---

## 25 December 2026 · Compression checks

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### tool_call_compression.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/compression/tool_call_compression.py` from the repository root.

**Result:** All three tool results reached compression. The subsequent model request used a summary. With no calls the example printed the no-compression explanation.

---

### advanced_compression.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/compression/advanced_compression.py` from the repository root.

**Result:** The low token threshold compressed three notes. With --count, the manager summarized two notes and left the third uncompressed. Both no-tool controls printed the explanation.

---

### compression_events.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/compression/compression_events.py` from the repository root.

**Result:** The async stream emitted a compression event with three results and character counts, then the final answer. A no-tool response reported the missing event.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### agent_run_cancel_persistence.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/background/agent_run_cancel_persistence.py` from the repository root.

**Result:** A fast story completed. A longer stream stopped after 60 characters. Reopening SQLite by session and run ID returned the partial text and assistant message. A simulated model error raised. PostgreSQL selection and missing configuration were checked with a local substitute.

---

### cancel_run.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/13_advanced/background/cancel_run.py` from the repository root.

**Result:** The fast response finished before the timer. A delayed response triggered the real timer and the cancelled outcome survived the completion event.

---

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [session_metrics.py](metrics/session_metrics.py)

**PASS** · The two scripted 17-token calls produced session totals of 17 then 34. A simulated provider rejection surfaced as an error.

### [metrics.py](metrics/bookstore.py)

**PASS** · Two assistant calls yielded 34 tokens, four cache reads, six reasoning tokens and zero audio tokens. The second request included the tool result. A simulated provider rejection surfaced as an error.

---

## 2026-12-24 · Background runs and cancellation

Each entry point below ran twice in both the development and demo environments with simulated OpenAI responses and network access blocked. Imports created no local state. All five scripts surfaced a simulated provider rejection. The 111 focused background, cancellation and event stream tests passed in each environment. Live provider calls, a real Redis service and cross-process deployments remain unverified.

### background_execution.py

**Status:** PASS (offline)

**Description:** Poll a summary, request cancellation during generation and pre-cancel another run.

`python cookbook/02_agents/13_advanced/background/background_execution.py`

**Result:** Temporary SQLite recorded the final states. A fast draft completed and a delayed draft was cancelled. The pre-cancelled invitation made no model request. A missing record retried, a pause stopped the script and polling timeout requested cancellation.

---

### background_execution_structured.py

**Status:** PASS (offline)

**Description:** Launch three structured background runs in separate sessions.

`python cookbook/02_agents/13_advanced/background/background_execution_structured.py`

**Result:** All three notes produced typed city cards. Stored dictionaries, JSON strings and model instances validated. Invalid cards, cancellation and unfinished runs surfaced as errors.

---

### background_streaming_resume.py

**Status:** PASS (offline)

**Description:** Reconnect to an in-memory stream by event index.

`python cookbook/02_agents/13_advanced/background/background_streaming_resume.py`

**Result:** The consumer closed at index 2 and replayed six events through index 8. A second timing delivered the remaining events live. Keepalives, gaps, duplicate indices and an already finished stream with no missed events all preserved the correct cursor.

---

### redis_event_stream_resume.py

**Status:** PASS (offline)

**Description:** Read the producer's stream through a separate Redis client.

`python cookbook/02_agents/13_advanced/background/redis_event_stream_resume.py`

**Result:** Two fakeredis clients shared a temporary server. Both replay and live tail returned the full tour. An unavailable connection stopped the script before model work. The original event stream was restored.

---

### cancel_run.py

**Status:** PASS (offline)

**Description:** Use a timer to cancel a synchronous story stream.

`python cookbook/02_agents/13_advanced/background/cancel_run.py`

**Result:** The fast story finished normally. The delayed response triggered a real cancellation. A subsequent completion event preserved the cancelled outcome. Incomplete streams and unrelated exceptions surfaced as errors.

---

## 2026-12-24 · Read individual tool timings

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### tool_call_metrics.py

**Status:** PASS (offline)

**Description:** Compare model usage with tool timings for two local inventory lookups.

`python cookbook/02_agents/13_advanced/metrics/tool_call_metrics.py`

**Result:** Two tool calls returned 8 and 21. The script printed individual durations and a model breakdown alongside the run total.

## 24 December 2026

Ran twice in each of the development and demo environments with network access blocked. Model replies were scripted. The local tools and event handlers ran directly.

### reasoning_agent_events.py

**Status:** PASS (offline)

**Description:** Stream reasoning events and answer text. Run `.venvs/demo/bin/python cookbook/02_agents/13_advanced/reasoning_agent_events.py` from the repository root.

**Result:** The asynchronous stream printed the start and completion events, counted one reasoning update and printed both answer chunks in order. A simulated provider error stopped the example.

---

## Previous results

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### advanced_compression.py

**Status:** TIMEOUT
**Tier:** untagged
**Description:** Demonstrates advanced compression. Timed out after 120s - likely making many API calls or stuck.
**Result:** Timed out after 120s.

---

### agent_run_cancel_persistence.py

**Status:** PASS
**Tier:** untagged
**Description:** Cancels an agent run mid-stream and verifies partial content and messages are preserved in the database.
**Result:** Completed successfully. Status=CANCELLED, content preserved, 2 messages persisted.

---

### agent_serialization.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates agent serialization. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### background_execution.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates background execution. Ran successfully and produced expected output.
**Result:** Completed successfully in 8s.

---

### background_execution_structured.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates background execution structured. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### basic_agent_events.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates basic agent events. Ran successfully and produced expected output.
**Result:** Completed successfully in 3s.

---

### cache_model_response.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates cache model response. Ran successfully and produced expected output.
**Result:** Completed successfully in 2s.

---

### cancel_run.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates cancel run. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### compression_events.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates compression events. Ran successfully and produced expected output.
**Result:** Completed successfully in 26s.

---

### concurrent_execution.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates concurrent execution. Ran successfully and produced expected output.
**Result:** Completed successfully in 49s.

---

### custom_cancellation_manager.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates custom cancellation manager. Ran successfully and produced expected output.
**Result:** Completed successfully in 8s.

---

### custom_logging.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates custom logging. Ran successfully and produced expected output.
**Result:** Completed successfully in 9s.

---

### debug.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates debug. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### metrics.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates metrics. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### reasoning_agent_events.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates reasoning agent events. Ran successfully and produced expected output.
**Result:** Completed successfully in 83s.

---

### retries.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates retries. Ran successfully and produced expected output.
**Result:** Completed successfully in 8s.

---

### tool_call_compression.py

**Status:** TIMEOUT
**Tier:** untagged
**Description:** Demonstrates tool call compression. Timed out after 120s - likely making many API calls or stuck.
**Result:** Timed out after 120s.

---

### redis_event_stream_resume.py

**Status:** PASS (live, real Redis)
**Tier:** untagged
**Description:** Demonstrates cross-process streaming resume with RedisEventStream: a producer starts a background streaming run writing events to Redis Streams; a separate observer (own RedisEventStream instance and client, sharing only Redis) replays missed events and tails live ones to completion. Verified with real OpenAI calls and fakeredis substituted for the Redis client (shared FakeServer = two clients of one Redis) - the exact cookbook code path minus the server: observer replayed missed events, tailed to terminal state, saw COMPLETED and the full output. Rerun against real Redis (./cookbook/scripts/run_redis.sh) when available.
**Result:** PASS against real Redis (redis-stack via run_redis.sh): observer replayed missed events and tailed 51 events to completion, saw COMPLETED and full output.

---

### background_streaming_resume.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates background streaming (background=True, stream=True) with disconnect and resume via the pluggable event stream (get_event_stream). Run live with real OpenAI calls: consumed 3 SSE events, disconnected, run continued in background; replay() returned the 8 missed events and tail() streamed to the terminal state (index 10), with final status COMPLETED and the full poem retrievable via aget_run_output. Also documents RedisEventStream configuration for multi-container resume.
**Result:** Live run PASS end to end (replay, live tail, terminal detection, final output).

---

### background_execution_concurrency.py

**Status:** PASS (live, real Postgres)
**Tier:** untagged
**Description:** Demonstrates the process-wide concurrency limit for background runs: 5 runs submitted (one session each), at most 2 execute at once, the rest wait as PENDING. Run live against pgvector Postgres with real OpenAI calls: all 5 completed in 14s, cap held. Also covered by unit tests in libs/agno/tests/unit/run/test_background_concurrency.py and libs/agno/tests/unit/agent/test_background_execution.py.
**Result:** PASS end to end.
**Observation:** Running the earlier version of this cookbook (all runs sharing the agent's default session) reproduced the known shared-session status-clobbering bug on cue - runs stuck at PENDING forever with free slots (different victims each run: 1 then 2). The transition-site fix ships in the durable run queue PR chain; the cookbook now uses one session per run, which is also the realistic shape.

---

### followup_instructions.py

**Status:** PASS

**Description:** An agent limited to Python documentation, with `followups=FollowupConfig(max_followups=3, ...)` (up to 3) carrying a separate follow-up model and domain instructions, asked for a sea poem it should decline.

**Result:** 2026-09-29, three live runs with gpt-5.5: the agent declined each time, and every follow-up stayed within Python documentation (docstring conventions, pydoc, library docs); none re-offered the poem. Separately, the prompt builder was checked live on four refusal scenarios in all three count modes (exactly 3, up to 3, 1 to 3), 5 runs each on gpt-5.6-luna and gpt-5.5: 2 to 7 of about 60 suggestions per mode pointed at the declined topic (a weather source, whether a Rust SDK is planned), against 51/60 and 26/60 with the previous prompt, and none re-offered the declined request itself.

---

### reasoning_agent_events.py

**Status:** PASS

**Description:** Moved the reasoning model off `o3-mini`, which OpenAI shut down on 2026-10-23 (404), to its listed replacement `gpt-5.6-sol`.

**Result:** Reasoning events stream and the final answer prints.

---
