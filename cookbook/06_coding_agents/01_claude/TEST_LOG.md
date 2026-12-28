# Claude cookbook test log

## 28 December 2026 · Offline checks

**Status:** PASS (offline)

**Description:** Checked `background_cancel.py`, `claude_agentos.py`, `claude_mcp_tools.py`, `claude_media.py`, `claude_native_sdk.py`, `claude_retries.py`, `claude_session.py`, `claude_session_agentos.py`, `compaction.py`, `metrics.py`, `metrics_agentos.py`, `session_busy_agentos.py`, `structured_output.py`, `structured_output_tools.py`, `transcript_store.py`.

**Result:** Checked retries, cancellation, compaction, metrics, structured output, media, MCP tools and transcript storage with temporary data or simulated responses. Inspected the session prompts and verified in-process health and configuration routes.

---

## 2026-12-25 · Claude session setup

Both development and demo environments imported the script without credentials and ran it with temporary state and network access blocked.

### claude_session_agentos.py

**Status:** PASS (offline)

**Description:** Build the session app and intercept the call to serve it.

**Result:** The registered Claude agent held the configured PostgreSQL adapter. The API exposed session routes and startup requested the module app with reload. No CLI, server, database connection or persistence was tested.

---

### transcript_store.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/transcript_store.py` in both development and demo with temporary state and scripted SDK events. Reopened real SQLite with two agent instances using scripted Claude session events.

**Result:** Native resume retained the same session ID and appended a transcript entry. An empty store, missing PostgreSQL URL, changed session ID, stale mirror and failed second turn stopped the script. No PostgreSQL connection was made. Live provider behavior remains unverified.

### claude_native_sdk.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/claude_native_sdk.py` in both development and demo with temporary state and scripted SDK events. Replayed Claude message types against the native entry point.

**Result:** Streamed text and the final-message fallback each printed one answer. Empty, incomplete and failed responses exited nonzero. Live provider behavior remains unverified.

### metrics.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/metrics.py` in both development and demo with temporary state and scripted SDK events. Inspected a plain turn, a streamed report review and saved metrics.

**Result:** The fixture supplied 8 tokens per turn and 16 in SQLite, with cache counts, model details and cost. Missing usage did not break reporting. Failed first or second turns exited nonzero. Live provider behavior remains unverified.

### claude_media.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/claude_media.py` in both development and demo with temporary state and scripted SDK events. Inspected staging and restoration across two temporary workspaces.

**Result:** Both the repository diagram and notes reached the first prompt as paths. The second turn restored their bytes in its own workspace and received updated paths. Staging cleanup succeeded on normal and failed turns. Live provider behavior remains unverified.

### structured_output.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/structured_output.py` with scripted SDK responses in temporary directories in development and demo. Network and SDK processes were blocked.

**Result:** The default and streaming modes returned a typed summary of shipping.py. The JSON Schema override returned an integer count. All three modes rejected a missing field. Live generation remains unverified.

### structured_output_tools.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/structured_output_tools.py` with scripted SDK responses in temporary directories in development and demo. Network and SDK processes were blocked.

**Result:** Normal and streaming runs returned Nina's checklist and exposed Read only in public tool history. Both rejected a malformed checklist. Live generation remains unverified.

### background_cancel.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/background_cancel.py` with disposable storage and the framework's scripted SDK fixtures in development and demo. Network and SDK processes were blocked.

**Result:** The stream delivered the first text, the SDK handle was interrupted and SQLite returned CANCELLED. A fast answer reached COMPLETED and an injected failure exited nonzero. The import created no files. The in-process server returned 202, cancelled an active turn, and retained the terminal status after restart. Live Claude behavior remains unverified.

### compaction.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/compaction.py` with disposable storage and the framework's scripted SDK fixtures in development and demo. Network and SDK processes were blocked.

**Result:** Sent `/compact` through the real adapter. The native hook options recorded the manual trigger. The stand-in wrote a boundary and summary through the real Agno transcript store, then loaded them through a different working directory and database connection. A missing summary stopped the demo. Live Claude behavior remains unverified.

### claude_retries.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/claude_retries.py` with disposable storage and the framework's scripted SDK fixtures in development and demo. Network and SDK processes were blocked.

**Result:** Ran a first-attempt success, one retry, two retries, exhaustion and a non-retryable turn limit. The retry reused the SDK session. The script displayed only the final answer, observed one- and two-second backoffs and exited nonzero on failures. Live Claude behavior remains unverified.

### session_busy_agentos.py (2026-12-24)

**Status:** PASS (offline)

**Description:** Loaded the app and checked the direct server entry point for `cookbook/06_coding_agents/01_claude/session_busy_agentos.py` twice per environment. Held the Claude adapter at a local gate while issuing two more requests in the same session. No live Claude runs.

**Result:** The background run returned 202. Both overlapping requests returned 409 with `session_busy` before reaching the adapter. After a completed status, the retry returned 200. The two framework test files passed all 24 cases, including repeated conflicts and a successful retry on one real loopback connection.

---

### metrics_agentos.py · 2026-12-24

**PASS local** — Ran the entry point for `.venvs/demo/bin/python cookbook/06_coding_agents/01_claude/metrics_agentos.py` in development and demo with Uvicorn on an ephemeral loopback port, temporary files and the framework's scripted SDK fixtures. The local server returned usage for JSON and streamed requests. The session and list agreed on 16 simulated tokens. An explicit refresh showed two runs and model usage. Replayed the README curl commands separately. The import created no app or database. Live SDK calls were not run.

All examples now live in this directory. Earlier entries retain the paths and
filenames used at the time of each run. See the final section for validation
of the consolidated paths.

## Earlier framework examples


## 2026-10-10

### structured_output_tools.py (2026-10-11)

**Status:** PASS (claude-sonnet-4-6)

**Description:** `output_schema=DiskUsage` with a Bash call (`du -sh .`), non-streamed and streamed, then a `RootModel[List[str]]` schema.

**Result:** Both runs returned a `DiskUsage` with `content_type` DiskUsage. `run.tools` held only `Bash`, the stored history held only the `du` result, and the streamed tool events were `['Bash']`: the `StructuredOutput` delivery call is not recorded. The list-rooted schema was refused with `ValueError` before the run.

---

### structured_output.py (review follow-ups, 2026-10-11)

**Status:** PASS (claude-sonnet-4-6)

**Description:** Review of the output_schema change. Live: a model schema with a Bash call, non-streamed and streamed; a stored run read back; a `RootModel[List[str]]` and an array JSON Schema; AgentOS `output_schema` form field non-streamed, streamed, with `use_json_schema`, the run view, and a background run; then the cookbook rerun after the fixes.

**Result:** Found and fixed: (1) Claude Code's `StructuredOutput` delivery call was recorded as a tool call (`run.tools` held Bash plus StructuredOutput with the acknowledgement as its result, the stream emitted a `ToolCallStarted` for it, and the stored history carried `tool result: Structured output provided successfully`); it is now dropped on both paths and the object still comes from the result message. (2) An array-rooted schema made the whole run fail with the API's `400 tools.N.custom.input_schema.type: Input should be 'object'`; it is now refused with `ValueError` before the run on both harnesses. AgentOS: `content_type` DynamicModel with the parsed dict on every path, `dict` with `use_json_schema`. Cookbook reran unchanged after the fixes.

---

### structured_output.py

**Status:** PASS

**Description:** `output_schema=ProjectSummary` (nested Pydantic list) with Read and Glob tools: a non-streaming run, a streaming run, then a per-run JSON Schema dict overriding the agent's model.

**Result:** Non-streaming content was a `ProjectSummary` with three files, `content_type` "ProjectSummary". The streaming `RunCompleted` event carried a `ProjectSummary`. The per-run schema returned `{'python_files': 13}` with `content_type` "dict" (13 is correct). Also checked through AgentOS: `POST /agents/claude/runs` with an `output_schema` form field returned `content_type` "Capital" and `{'city': 'Paris'}`.

---

### metrics_agentos.py --verify

**Status:** PASS

**Description:** Through the AgentOS test client: a non-streamed run, a streamed run with a Bash call, then `GET /sessions/{id}`, `GET /sessions` and `GET /metrics`. Asserts the session total equals the two runs and that the daily aggregation counts both runs.

**Result:** Run 1: 7 tokens, $0.0195. Run 2 (RunCompleted event): 123 tokens, $0.0348, time to first token 6.1s. Session: 130 tokens, $0.0543; sessions list column 130; metrics page agent_runs_count 2, total_tokens 130.

---

### metrics.py

**Status:** PASS

**Description:** One plain turn, one streamed turn with a Bash call, then the session totals. Checks that `RunOutput.metrics` and the `RunCompleted` event carry tokens, cache usage, cost and duration, and that `session_data["session_metrics"]` equals the sum of the two runs.

**Result:** Run 1: 3 input, 4 output, 13802 cache read, 2665 cache write, $0.0208, 4.4s, with per-model entries for claude-sonnet-4-6 and the claude-haiku-4-5 helper model. Run 2 (streamed): 125 tokens, $0.0341, time to first token 5.5s. Session totals: 132 tokens, $0.0548 across 2 runs.

---

## 2026-10-09

### compaction.py (transcript read API)

**Status:** PASS

**Description:** Reran after replacing the cookbook's raw SQL on `agno_transcripts` with `db.get_transcript_entries(framework, project_key, session_id)`, keyed by the Claude session id stored on the Agno session.

**Result:** 29 rows before `/compact`, 39 after; the `compact_boundary` and summary entries were found at positions 33 and 34; replica B recalled the fact.

---

### compaction.py

**Status:** PASS

**Description:** Seeds a fact, adds three turns including a 1200-line filler document, sends `/compact` as the run input with a `PreCompact` hook registered through `options_kwargs`, prints the transcript rows the compaction produced, then resumes the session from a second agent instance with a different working directory.

**Result:** 35 transcript rows before, 45 after. The hook fired with trigger `manual`. Rows 39 and 40 were the `compact_boundary` system entry and the `isCompactSummary` user entry. Replica B resumed from the database alone and answered `tangerine-walrus-88` from the summary. A conversation of one turn returns "Not enough messages to compact", which is why the cookbook adds turns first.

---

### continue_from.py (finished runs always fork)

**Status:** PASS

**Description:** Reran after `continue_run(fork=False)` on a completed run was changed to behave like native agents: the continuation becomes a new sibling run with fork lineage instead of rewriting the source run. Also exercised live with `background=True` on a completed run (ALPHA -> BETA -> GAMMA, three runs in the session, source run untouched).

**Result:** Checkpoints listed at 3, 5 and 6; branch from step 3 kept only `echo alpha`; replayed turn returned DONE. The in-place-with-background ValueError is gone.

---

### continue_from.py (review fixes)

**Status:** PASS

**Description:** Reran after the review fixes: checkpoints are exposed per tool batch (one per sequential step, one per parallel batch, anchored at the batch's last transcript entry), `continue_from=0` starts a branch before the prompt, `continue_from="last_user"` replays the selected user turn rather than only the first, cancelled runs are rejected, and in-place continuation refuses `background=True`. The cookbook now asserts on the tool results the branch carries instead of on the model's wording, so a run where Claude batches both commands still passes.

**Result:** Sequential run: checkpoints at messages 3, 5 and the end; the branch from step 3 carried only the first result and answered with the first command. Replay of the whole turn completed. A separate parallel run exposed a single checkpoint at the batch end.

---
## 2026-10-09

### transcript_store.py

**Status:** PASS

**Description:** Replaces `session_store.py`. Runs replica A (first turn, stores a fact) and replica B (second agent instance, different working directory) against one database in a single process, printing the `agno_transcripts` rows after each step. Ran with the demo environment, claude-agent-sdk 0.2.110, Claude Code 2.1.250 and macOS Keychain login, both without flags (SQLite) and with `--postgres` (pgvector container).

**Result:** On this branch's schema (positions numbered from 1, `framework` and `agno_session_id` columns): SQLite: replica A mirrored rows 1 to 12; replica B replied with the stored password, kept the same Claude session id, and appended rows 13 to 21. Postgres: same, 12 rows then 9 new. A Postgres table left over from the earlier branch schema raised a schema mismatch and had to be dropped first; it is recreated on first use. No API key or custom `CLAUDE_CONFIG_DIR` was needed because the SDK copies credentials into the temporary config directory it uses for a store-backed resume.

---

## 2026-10-08

### session_store.py

**Status:** FAIL

**Description:** Launched the real two-process verification with claude-agent-sdk 0.2.148 using the shared demo environment and this worktree on PYTHONPATH. Both processes use fresh config directories.

**Result:** Process A reached Claude but returned `Not logged in`. Authentication for an empty config directory is not configured. Cross-process transcript resume remains unverified; this is not a passing integration run.

---

### Transcript and adapter unit tests

**Status:** PASS

**Description:** 70 agent tests passed, including SDK store conformance through one bound store per project, SQLite/AsyncSQLite persistence, key rewriting, retries, tools, and resume fallback. The optional summary contract is not implemented.

**Result:** Unit coverage passes; real SDK verification is separate.

---

### session_store.py (authenticated rerun)

**Status:** PASS

**Description:** Used the existing `ANTHROPIC_API_KEY` exported by `.envrc`, inherited by both child processes. No credential values were read or printed. Ran the demo environment with this worktree's `libs/agno` on PYTHONPATH and debug/monitor flags unset.

**Result:** Process A replied `OK` and stored the SDK transcript. Its Agno run history was deleted. Process B, with a separate empty config directory, replied `cobalt orchard 742`. Verified with the per-run ClaudeSDKClient implementation.

---

### PostgreSQL transcript conformance

**Status:** PASS

**Description:** Executed the SDK store contracts on PostgresDb and AsyncPostgresDb against disposable schemas in PostgreSQL 18. SQLite and AsyncSQLite also pass. The optional summary contract is not implemented. Tests use one bound store per project to reconcile the SDK suite's caller-selected project keys with this adapter's binding.

**Result:** Both PostgreSQL variants pass. A database transaction serializes position allocation across processes; the SQLite restart test resets the in-memory counter while holding time constant and verifies append order.

---

### Exact phase 1 source verification

**Status:** PASS

**Description:** Checked the committed phase 1 source independently of phase 2 in an isolated archive. Verified the imported Agno path before testing.

**Result:** 72 phase 1 agent tests passed and the original query-based adapter passed the real two-process resume test. Four additional missing-table/empty-batch tests cover every transcript DB adapter. Guard mutation checks all failed their named tests when the guard was removed and passed after restoration.

**Environment:** Python 3.12; claude-agent-sdk 0.2.148; openai-codex 0.162.0; SQLAlchemy 2.0.52, matching the demo environment. Fresh setup resolved SQLAlchemy 2.1.4, which reproduced six unrelated mypy errors on the unchanged base; validation passes with 2.0.52.

---

## 2026-10-08: background lifecycle

### background_cancel.py

**Status:** PASS

**Description:** Ran the real SDK with this worktree imported. Started a detached streamed run, cancelled after the first content event, drained the SSE stream, and read the stored run. Claude used the API key exported by `.envrc`. Codex used `gpt-5.6-luna`, read-only sandboxing and `approval_mode="deny_all"`.

**Result:** The SDK turn was interrupted and the final output and database row were CANCELLED. Both the shared demo environment and the env-gated integration tests in the worktree's development environment passed.

---

### Lifecycle and regression suite

**Status:** PASS

**Description:** 736 tests covering external agents, native background execution, cancellation, event streams, status persistence, queue retries/fencing, scoped reads and A2A. All five real integration cases were enabled and passed: Claude two-process resume, Claude cancel, Codex cancel, sync PostgreSQL transcripts, async PostgreSQL transcripts.

**Result:** 736 unit/regression tests passed; 5 integration tests passed, none skipped. One existing AsyncMock warning arose in the unchanged native save-fencing test. Required format and validation scripts passed with SQLAlchemy 2.0.52.

---

### Transcript mirror failure regression (2026-10-08)

**Status:** PASS

**Description:** The installed SDK parser and mirror batcher were driven with synthetic transport
frames and a transcript store that rejects every append. All three attempts failed. The completed
response retained its content and exposed `transcript_persistence_failed` in run metadata.
Streaming/non-streaming unit regressions also verify warning serialization and persisted history.

**Result:** Durability failure is visible without reexecuting completed work. This is a local SDK
fault-injection test, not a live provider run. Phase 1 agent tests: 78 passed. Format and validation pass.

### Lifecycle persistence review regressions (2026-10-09)

**Status:** PASS

**Description:** Injected terminal database failures in sync/async SQLite queue runs, with both
streaming modes and transient/permanent failures. Tickets retry and do not report success over
an unfinished run. Real sync/async PostgreSQL tests cover session-identity fencing and rollback
when session storage fails. In-memory SQLite async polling retains the completed run.

**Result:** 751 unit/regression tests, 12 external-agent PostgreSQL integration tests and 13 existing
native PostgreSQL tests passed. Format and validation passed. These are persistence fault-injection
checks; the earlier live provider cancellation runs were not repeated.

---

### session_store.py (transcript schema revision)

**Status:** PASS

**Description:** Reran the two-process verification after scoping transcript rows by framework, project, session and subpath, numbering positions per transcript and recording the owning Agno session. Used claude-agent-sdk 0.2.95 from the demo environment, the `ANTHROPIC_API_KEY` from `.envrc` and empty config directories.

**Result:** Process A replied `OK`; process B, with its Agno run deleted, replied `cobalt orchard 742`. The PostgreSQL contract test (PostgresDb and AsyncPostgresDb) passed against PostgreSQL 14.


## Refreshed starting examples


Latest configuration/API validation is recorded at the end; the original run below used the earlier model.

**Date:** 2026-10-09 (Europe/London)

**Source:** main `ff9b86d5be5245bd349e55c459bce45ba3d3cc21` plus this PR's cookbook/test changes, run from an isolated worktree before commit. The imported Agno path was the worktree's `libs/agno/agno/__init__.py`, not a released wheel or the user's checkout.

**Environment:** Python 3.12.8; editable Agno 3.1.2; SQLAlchemy 2.0.52; pytest 9.1.1. Fresh worktree development venv. Existing local CLI authentication; no credential values read or printed.

**Harness:** claude-agent-sdk 0.2.165; Claude Code 2.1.294; model claude-sonnet-4-6.

**Command:** `AGNO_TEST_CLAUDE_SDK=1 AGNO_TEST_CODEX_SDK=1 .venv/bin/python -m pytest libs/agno/tests/integration/agents/test_harness_cookbooks.py -q -o addopts=''`. Both providers together: 8 passed in 70.07 seconds; none skipped; no retries.

### basic.py

**Status:** PASS

**Description:** Real one-shot Agno wrapper run with the inclusive shipping-threshold prompt.

**Result:** Returned zero-dollar shipping and a COMPLETED RunOutput. A separate run with an invalid model exited 1 at the terminal-status assertion. A provider failure cannot silently pass this example.

---

### native_sdk.py

**Status:** PASS

**Description:** Same prompt/model using the native SDK directly.

**Result:** Returned zero-dollar shipping, a native Claude session ID and successful terminal status. This is a one-shot API comparison, not a timing benchmark or native-resume test.

---

### tools.py

**Status:** PASS

**Description:** Real streamed review of shipping.py and orders.json through the Agno wrapper.

**Result:** Text deltas and tool start/end events appeared; returned tool data contained the fixture's subtotal and boundary values. The answer correctly explained fees 8, 0, 0. The final RunOutput completed with successful tool data. Fixture file hashes stayed unchanged.

---

### agent_os.py

**Status:** PASS

**Description:** Started this exact server script on a loopback port with a temporary SQLite directory. Exercised health, agent discovery, one non-streaming tool run and one SSE tool run in independent sessions. Retrieved both runs through GET /agents/{id}/runs/{run_id}?session_id=... .

**Result:** Both runs were COMPLETED and retained two Read results each. The SSE response contained 146 events in this run, including RunStarted, RunContent, ToolCallStarted, ToolCallCompleted and RunCompleted. IDs were consistent; no RunError/RunCancelled appeared. Both answers correctly explained the boundary. Fixture hashes were unchanged. Event counts vary and are not acceptance thresholds.

---

## Limits

**Clean-install follow-up:** This provider's four cases also passed in the
minimal README environment: agno[os,sqlite], the pinned SDKs, pytest and
pytest-asyncio, with SQLAlchemy 2.1.4. Both providers together: 8 passed in
74.15 seconds. The first collection attempt exposed a missing pytest-asyncio
setup instruction; it was corrected before rerunning. See the root test log.

No browser disconnect, server restart, native transcript recovery, production authorization, queue retry, compaction, approval, subagent or sandbox-replacement claim is made by these tests. API access was real loopback HTTP, not an in-process ASGI mock. The SQLite result checks are separate from native conversation durability. Older tests in cookbook/06_coding_agents retain their historical scope.


## Claude configuration update — 2026-10-09

**Source:** `codex/harness-cookbooks` in `/Users/ab/code/agno`, based on
`d36a67ebe4` plus the configuration changes in this PR. Main's merged setup
changes (#10920) are included. This follow-up ran in the user's normal checkout.

### Native model identifier

**Status:** FAIL

**Description:** First attempted the requested `sonnet-5-5` literal using the
native SDK example, before testing the wrapper.

**Result:** The SDK returned `unrecognized_model` and exited 1. No automatic
retry was performed. The user supplied the full ID `claude-sonnet-5-5`; all four
examples now use that literal without a model environment override.

---

### Full-ID standalone and AgentOS acceptance

**Status:** PASS

**Description:** With `claude-sonnet-5-5`, ran the native/basic/tools scripts and
real AgentOS HTTP/SSE/persisted-result checks. Added a fifth Claude test that
reuses the native example's `ClaudeAgentOptions` directly in `ClaudeAgent`.

**Result:** The initial four Claude cases passed in 28.25s in `.venv`.
The expanded combined Claude/Codex suite passed all nine cases in 70.28s in
`.venvs/claude-dx-validation`, with no skips or retries. Claude HTTP results
contained two Read results each and correct fees of 8, 0, 0. Fixture hashes
were unchanged. After giving the new native-options test an explicit async
120-second timeout, that final test passed again in 2.88s. The input options
object retained its original resume, streaming and tool configuration.

**Environment:** Python 3.12.8; editable Agno 3.1.2 from this checkout;
claude-agent-sdk 0.2.165; bundled Claude Code 2.1.294. Clean validation used
SQLAlchemy 2.0.52, pytest 9.1.1 and pytest-asyncio 1.4.0. Existing local CLI
credentials were used; no credential values were logged.

---

### Configuration and session regressions

**Status:** PASS

**Description:** Tested typed options, named overrides including empty/false
values, independent configuration containers, callback/service identity,
legacy deprecation and precedence, conflicting session/stream settings,
transcript-store injection, checkpoint exclusions and SDK-optional imports.
Exercised typed options through sync and async runs, streaming and non-streaming,
including a second run that resumes the native session.

**Result:** 192 external-agent unit tests passed. The final focused Claude
configuration/session suite passed all 45 cases. Native skills/plugins option
forwarding is covered by configuration tests; real skill/plugin execution was
not tested. The earlier durability and deployment limits still apply.


## Shared adapter API update — 2026-10-09

### basic.py, native_sdk.py, tools.py and agent_os.py

**Status:** PASS

**Description:** Reran the combined opt-in live suite after switching basic.py
to the shared failure-aware printer and making adapter constructors keyword-only.

**Result:** All nine Claude/Codex cases passed in 61.99s, including the four
Claude script/HTTP cases. The full run also checks native Claude options.
Model and SDK versions are unchanged from the preceding entry. Runs used the
normal checkout at `924d4ceb90` plus the API update. Fixture integrity and stored
tool output checks passed. Full evidence and limits are in the
[root test log](../../93_frameworks/TEST_LOG.md#shared-adapter-dx-for-32--2026-10-09).

The shared regression suite passed 265 cases, including both sync/async printers
for success, error and cancellation, keyword-only signatures, unsupported media
rejection, SDK metadata compatibility and public typing.


### Live failed-run printing

**Status:** PASS

**Description:** Loaded each basic example without its main block, changed the
model only in memory to `invalid-harness-cookbook-model`, and invoked the printer.

**Result:** Both native providers rejected the request. Each wrapper displayed
`Run failed` and `Status: ERROR`, raised `AgentRunException`, and exited 1.
No example source or model default was changed, and neither check was retried.


### Example configuration cleanup — 2026-10-09

**Status:** PASS

**Description:** Removed explicit turn and dollar limits from all four Claude
examples and corrected the root README's description. Ran the four-example
pattern check, compileall and whitespace checks.

**Result:** Static checks pass. No live model calls were rerun for this
configuration-only cleanup; previous live results describe the earlier limits.


## Claude live acceptance without explicit limits — 2026-10-09

### native_sdk.py, basic.py, tools.py, agent_os.py and typed options

**Status:** PASS

**Description:** Ran the five Claude acceptance cases on clean source
`78f321ba9ddd3d7c32221ced4c8d9df0c61dff96` from `/Users/ab/code/agno`, after
removing explicit turn and dollar limits. Command:

```bash
AGNO_TEST_CLAUDE_SDK=1 .venvs/claude-dx-validation/bin/python -m pytest \
  libs/agno/tests/integration/agents/test_harness_cookbooks.py -k claude -q
```

**Result:** 5 passed, 4 Codex cases deselected, in 29.47s. No skips or automatic
retries. This made six successful model calls: three standalone examples, two
AgentOS HTTP runs (non-streaming and SSE), and native-options reuse. Native and
wrapped basic answers correctly gave zero shipping at the threshold. The tools
script and both HTTP outputs correctly gave fees 8, 0, 0; each HTTP run stored
two Read results and COMPLETED status with no metadata warnings. Fixture hashes
were unchanged. The input native options retained their original configuration.

**Environment:** Python 3.12.8; editable Agno 3.1.2 imported from this checkout;
Claude SDK 0.2.165 / CLI 2.1.294; literal model `claude-sonnet-5-5`; SQLAlchemy
2.0.52; pytest 9.1.1 and pytest-asyncio 1.4.0. Existing local CLI authentication
was used without reading or logging credentials. Output, HTTP events and stored
results are retained locally under `.context/claude-live-no-limits/`.

### Live failure behavior

**Status:** PASS

**Description:** Loaded the current basic example, set an invalid model only
in memory and invoked its printer. No source defaults were changed.

**Result:** Claude rejected the model; the wrapper displayed `Run failed` and
`Status: ERROR`, raised `AgentRunException` and exited 1. No retry was performed.

These results verify the current Claude cookbook flows. They do not establish
live history/resume, compaction, disconnect survival, durable retries,
multi-replica recovery, skill/plugin execution or sandbox isolation.


### Claude streamed tools through print_response — 2026-10-09

**Status:** PASS

**Description:** Simplified `claude/tools.py` to
`result = agent.print_response(prompt, stream=True)`. The live test executes
its actual main block, checks the Tool Calls panel, and reads the returned
RunOutput to verify successful tool results contain both fixture files.

**Result:** 1 passed, 8 deselected in 6.71s, without retries, using
`AGNO_TEST_CLAUDE_SDK=1` and `-k 'claude and tools'`. Claude returned COMPLETED,
two successful Read results and correct shipping fees. Fixture hashes remained
unchanged. Tested `e1d1f5a48c` plus this update in the normal checkout, with the
same SDK/model environment as the preceding live acceptance run. Required
format/validation scripts and the provider pattern check passed. Raw evidence
is retained under `.context/claude-tools-printer/`.


## Consolidated paths — 2026-10-09

### ../00_quickstart/claude_basic.py, claude_native_sdk.py, ../00_quickstart/claude_tools.py and claude_agentos.py

**Status:** PASS

**Description:** Ran the actual examples from this directory, alongside the
existing advanced examples, through the updated live acceptance suite.

**Result:** All nine combined Claude/Codex cases passed in 60.23s with no skips
or retries. Correct shipping answers, actual tool data, HTTP/SSE, saved results
and fixture integrity checks passed. Native Claude options reuse also passed.
Source was `1d91efd765` plus the path consolidation in the normal checkout;
SDK/model versions are unchanged from the preceding runs. See the
[root log](../../93_frameworks/TEST_LOG.md#consolidated-framework-paths--2026-10-09) for complete
evidence and limits. This does not rerun this directory's advanced examples.


## Streaming examples — 2026-10-09

**Status:** PASS

**Description:** ../00_quickstart/claude_basic.py and claude_native_sdk.py stream their text. transcript_store.py uses streaming printers for both turns, the requested claude-sonnet-5-5 model, and no explicit turn/budget limits.

**Result:** All ten live acceptance cases pass in 60.88s. Additional live structured-output and transcript runs pass. Full format/validation, compile, whitespace and starting-example pattern checks pass. See the [shared test log](../../93_frameworks/TEST_LOG.md#streaming-examples--2026-10-09) for commands, versions, evidence and the corrected transcript test-wrapper failure.


---

### claude_retries.py (review follow-up)

**Status:** PASS

**Description:** Reran after two base-class changes from the review: a streamed retry now emits a `retry` warning event between the failed attempt's output and the new attempt (also stored in the run's warnings), and a non-streamed retry keeps the tool calls of failed attempts, which the adapters leave in `run_state["tools"]`. Live check with an injected failure after a Bash call.

**Result:** Non-streamed: two attempts, same SDK session, stored run has both Bash calls (before the change it had one, while the streamed run had two). Streamed: unchanged, both calls kept. The four cookbook cases pass as before.

---

### claude_retries.py (demonstration rewrite)

**Status:** PASS

**Description:** The cookbook now injects the failure itself: the first attempt is cut off with a simulated transient error at the SDK result message, after the session started. Runs four cases with `retries=2`, `delay_between_retries=1`, `exponential_backoff=True`: one failure then success, more failures than retries, `max_turns=1` with retries left, and the default `retries=0`.

**Result:** Case 1: two attempts, the retry resumed the same SDK session id and answered. Case 2: three attempts with 1s then 2s backoff, run ended in ERROR with the last error. Case 3: one attempt, `error_max_turns` logged as not retryable. Case 4: one attempt, ERROR. Separately verified streaming with the same injection: two attempts, same session id, RunCompleted, and the stored run kept the tool calls from both attempts.

---

### claude_retries.py

**Status:** PASS

**Description:** Ran the cookbook with claude-agent-sdk from the demo environment, then a fault-injection run with the real SDK: the first attempt's result message was made to raise after the SDK session had started, with `retries=2`.

**Result:** The cookbook answered normally. In both streaming and non-streaming runs the first attempt failed, the retry resumed the SDK session the failed attempt started (same session id stored on the Agno session) and completed with `pong`.

---

### claude_retries.py (non-retryable errors)

**Status:** PASS

**Description:** Reran with error classification added. Live run with `max_turns=1`, `retries=2` and a prompt that needs two tool calls, then the fault-injection run that raises a generic error after the SDK session starts.

**Result:** The `max_turns` run ended after one attempt with `error_max_turns` and logged that it was not retried (before the change it ran three attempts, three turns against a limit of one). The injected transient error was still retried, resumed the same SDK session and completed with `pong`.

---

### continue_from.py (2026-10-08)

**Status:** PASS

**Description:** Live run with claude-agent-sdk 0.2.95 and `claude-sonnet-4-6` on SQLite transcript storage. A two-step Bash turn listed checkpoints at both tool results and the end. Continuing from the first tool result with a question produced a branch that only knew `echo alpha`; `continue_from="last_user"` replayed the turn as a forked sibling. Separately, with `claude-haiku-4-5`, exercised AgentOS `/checkpoints` and `/continue` (non-stream and SSE), an in-place streamed continue, and a replay of a non-first turn that kept earlier context.

**Result:** Continue and checkpoints work end to end against the real SDK. Files touched after a checkpoint are not rewound.


### claude_agentos.py — DX review refresh, 10 October 2026

**Status:** PASS

**Description:** Restored the standalone server command and streaming curl request in the module docstring. Imported the actual example and verified the configured agent ID and `/agents/{agent_id}/runs` OpenAPI route without a model call.

**Result:** Startup configuration and documented route/ID checks passed. The merged-main refresh also passed 310 adapter/background-stream tests, including metrics, replay, typed options and persistence. `scripts/format.sh` and `scripts/validate.sh` passed in `.venvs/claude-dx-validation`; this entry does not claim a new live provider run. Existing live results above retain their original source/version scope.

### claude_media.py

**Status:** PASS (2026-10-10, claude-sonnet-4-6)

**Description:** Attaches a solid red PNG and a text file with a codename to one run via `images=` and `files=`. Checks the answer names both, that the run's `input` records the attachments, and that `cwd/.agno/uploads` is gone afterwards. Also verified through the AgentOS API with multipart uploads of a PNG and a text file, non-streamed and background-streamed.

**Result:** "The image is red, and the release codename in the notes is tangerine-walrus-88." Attachments recorded on the run, staging folder removed. Over HTTP: the non-streamed run answered both questions and recorded the files; the background stream completed with the answer. Audio attachments return a 400 or a `RunError` event instead of the earlier 500 or broken stream.

---

### claude_media.py (later turns re-read earlier attachments)

**Status:** PASS (2026-10-10, claude-sonnet-4-6)

**Description:** Added a second step: a new agent instance with its own working directory (standing in for another replica) asks Claude to read the earlier run's notes file again. Earlier runs' attachments are re-staged from the recorded run input before each turn, under their original run folders, and removed afterwards; when the replica's working directory differs, the prompt names the new path. Also reran the multi-turn check: image attached on replica A, recalled without tools after cleanup, recalled on replica B resumed from the database, and re-read with the Read tool on replica B.

**Result:** The later turn on the other replica quoted the owner line from the re-staged file. Replica B answered the colour from memory and, asked to re-read, opened the re-staged image (before this change it reported the file missing).
### Overlapping turns on one session (2026-10-10)

**Status:** PASS (claude-sonnet-4-6)

**Description:** Soak finding: a second turn on a session whose first turn was still running was accepted and appended to the same transcript. Reproduced with two concurrent `arun` calls on one session, the first running a 6s shell command. Fixed with a one-turn-per-session check in the base class (in-process turns and pending or running run rows).

**Result:** Before: both turns ran and both appended to the session's transcript concurrently. After: the second turn raises `SessionBusyError` in under a millisecond naming the run in flight, no run row is written for it, the first turn completes, and a turn sent afterwards runs normally.

---

## 2026-10-11 release acceptance

Framework source: `9e1f77f52a9bb16ee5dde3ccff9fa2491e86db5f`. Python 3.12, Claude SDK 0.2.165, Codex SDK 0.162.1. Claude uses `claude-sonnet-5-5` with API-key authentication; Codex uses `gpt-5.6-luna`. Separate native homes and working directories per example. Cookbook configuration updates in this batch use typed options and remove incidental run limits; explicit limits remain in limit/recovery demonstrations.

### claude_native_sdk.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 4.7 seconds.

---
### ../00_quickstart/claude_basic.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 4.7 seconds.

---
### ../00_quickstart/claude_tools.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 8.7 seconds.

---
### claude_mcp_tools.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 7.1 seconds.

---
### claude_session.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 45.7 seconds.

---
### transcript_store.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 13.5 seconds.

---
### metrics.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 7.5 seconds.

---
### structured_output.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 47.5 seconds.

---
### structured_output_tools.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 9.7 seconds.

---
### claude_media.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 10.4 seconds.

---
### compaction.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 23.9 seconds.

---

### session_busy_agentos.py (2026-10-12)

**Status:** PASS (claude-sonnet-4-6)

**Description:** AgentOS served in-process; a background turn running a 10s shell command; two more turns for the same session sent over one raw keep-alive connection while it ran; a third sent on the same connection after it finished.

**Result:** Before the fix, the 409 for a busy session reached the catch-all exception handler, which re-raises after responding, so uvicorn logged a traceback and closed the connection: the second request on the same connection failed with `RemoteDisconnected`. After: both busy-time requests answered 409 with `error_id: session_busy` on the same connection with keep-alive intact, the first turn completed, and the next turn on that connection answered 200.

---

## Offline verification, 2026-12-24

These checks used simulated responses, local SQLite and no live tools.

### claude_session.py, claude_mcp_tools.py

**Status:** PASS (offline)

**Description:** Built the adapter and intercepted the prompts.

**Result:** Both session turns used the same ID. The tools agent included its MCP configuration.

---

### claude_retries.py

**Status:** PASS (offline)

**Description:** Forced an exception inside the temporary SDK patch.

**Result:** Import left the original method untouched. The patch was active during execution and restored after failure.

---

### structured_output.py, structured_output_tools.py

**Status:** PASS (offline)

**Description:** Supplied local typed and dictionary results.

**Result:** The response assertions passed. The simulated Bash tool event was recorded and an array schema was rejected by the stand-in.

---
