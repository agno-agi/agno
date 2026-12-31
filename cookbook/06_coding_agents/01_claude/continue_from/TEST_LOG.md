# Test log

## 28 December 2026 · Offline checks

**Status:** PASS (offline)

**Description:** Checked `agentos_api.py`, `background_continue.py`, `continue_finished_run.py`, `fork_from_checkpoint.py`, `recover_failed_tool_run.py`, `replay_user_turn.py`, `subagent_checkpoints.py`.

**Result:** Replayed continuation, forking, background execution, tool failure recovery and subagent checkpoint examples with simulated turns. Checked the AgentOS example in process.

---

### continue_finished_run.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/continue_from/continue_finished_run.py` in both development and demo with temporary state and scripted SDK events. Followed a completed turn and injected an initial failure.

**Result:** The follow-up used a distinct ID, retained the full message boundary and preserved the original in SQLite. A failed first turn stopped before branching. Live provider behavior remains unverified.

### fork_from_checkpoint.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/continue_from/fork_from_checkpoint.py` in both development and demo with temporary state and scripted SDK events. Forked after separate reads and simulated a missing checkpoint.

**Result:** The branch kept the first result with tools disabled. The saved file contained both figures. Missing checkpoints and failed requests exited before forking. Live provider behavior remains unverified.

### replay_user_turn.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/continue_from/replay_user_turn.py` in both development and demo with temporary state and scripted SDK events. Changed the local files between turns.

**Result:** The replay sent the original prompt and found both files. The new question at boundary zero returned counts of one and two. Both runs pointed to the source. Failure stopped before replay. Live provider behavior remains unverified.

### background_continue.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/continue_from/background_continue.py` in both development and demo with temporary state and scripted SDK events. Ran a streaming background continuation in process.

**Result:** Read and RunCompleted events reached the stream, the stored answer corrected line five and the script waited for background cleanup. A failed initial turn did not continue. Live provider behavior remains unverified.

### recover_failed_tool_run.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/continue_from/recover_failed_tool_run.py` in both development and demo with temporary state and scripted SDK events. Exercised the actual local invoice handler twice, then simulated turn exhaustion in normal and streamed runs.

**Result:** The operation left one receipt. Recovery retained the completed tool ID and removed the MCP server. No branch ran after a different error or absent receipt. Live provider behavior remains unverified.

### subagent_checkpoints.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/01_claude/continue_from/subagent_checkpoints.py` in both development and demo with temporary state and scripted SDK events. Simulated a delegated CSV read and a missing parent checkpoint.

**Result:** Only the top-level Agent result was available as a tool checkpoint. The branch kept that result without new calls. A failed run or missing delegation stopped the script. Live provider behavior remains unverified.

### agentos_api.py · 2026-12-24

**PASS local** — Ran the entry point for `.venvs/demo/bin/python cookbook/06_coding_agents/01_claude/continue_from/agentos_api.py` in development and demo with Uvicorn on an ephemeral loopback port, temporary files and the framework's scripted SDK fixtures. The local server listed two tool checkpoints and the terminal step. Forking at the first checkpoint kept one tool result. A streamed follow-up from the end emitted RunCompleted. Both new runs pointed to the original. Replayed the README curl commands separately. The import created no app or database. Live SDK calls were not run.

## 2026-10-09

Environment: demo venv, claude-agent-sdk, claude-sonnet-4-6, SQLite transcript storage in a temporary workspace per run. A finished run is always continued as a new sibling run with fork lineage. Assertions are on files, tool results and lineage, not on the model's wording.

Finding while writing these: the SDK's default system prompt does not tell the model its working directory, so the Write tool wrote to `/slugify.py` and failed with a read-only file system error. Cookbooks that create files now set `system_prompt` naming the workspace. Bash was never affected because the subprocess runs in `cwd`.

### continue_finished_run.py

**Status:** PASS

**Description:** The source run writes `slugify.py` and runs it. The continuation asks for `test_slugify.py` covering "the function you just wrote" without naming it, then runs the tests. Asserts both files exist, the continuation has a new run_id with `forked_from_run_id` and `forked_from_message_index` set, the source run is unchanged, and the session holds two runs.

**Result:** Source replied `hello-world`; continuation wrote and ran the tests and replied `ok`. Two runs in the session, the second forked from the first.

---

### fork_from_checkpoint.py

**Status:** PASS

**Description:** Three Bash steps over a seeded `sales.csv` (count rows, sum amount, write summary.txt). Lists checkpoints, forks after the first step, and asks the branch without tools what it knows. Asserts the branch carries exactly the kept tool results, lineage, and that the source run and summary.txt are intact.

**Result:** Checkpoints at 3 (`5`), 5 (`500`), 7 (file written), 8 (end). The branch answered rows 5 and "not computed yet" for the total. summary.txt still on disk.

---

### replay_user_turn.py

**Status:** PASS

**Description:** Lists `notes/*.md`, adds `retro.md`, replays the prompt with `continue_from="last_user"`, then rewrites the prompt with `continue_from=0`. Asserts the replayed tool output contains the new file and that both branches carry lineage.

**Result:** Original answer `roadmap.md`; replay answered `retro.md, roadmap.md`; rewrite counted bullets per file. Three runs in the session.

---

### background_continue.py

**Status:** PASS

**Description:** Writes `fizzbuzz.py`, then continues with `background=True, stream=True, yield_run_output=True` to run it. Prints RunStarted, ToolCallStarted, ToolCallCompleted, RunContent and RunCompleted as they arrive, checks the final RunOutput and lineage, then reads the stored run. Ends with `await_background_runs()`.

**Result:** Events streamed live; final content `FizzBuzz`; stored run COMPLETED with two tool results. Before `await_background_runs()` was added, the script logged "Failed to complete event stream" on exit because the loop closed while the run was marking its event stream complete; the run itself was already COMPLETED. The helper was added to `agno.run.background` and the warning no longer appears.

---

### agentos_api.py --verify

**Status:** PASS

**Description:** Through the AgentOS test client: POST a three-step CSV run, GET `/checkpoints`, POST `/continue` with `fork=true` from the first checkpoint asking what the branch knows, POST `/continue` from `end` streamed with a question about the data, then list the session runs.

**Result:** Run replied `rows=5 total=500 max=east`; checkpoints 3, 5, 7, 8; the branch knew the row count and said the total was not computed yet; the streamed follow-up answered `east`; the session listed the source plus two forked runs.

---

### recover_failed_tool_run.py

**Status:** PASS

**Description:** Runs a script that appends one invoice entry to an audit log, deliberately hits `max_turns=1`, then forks from the failed run's end. Checks the completed tool result survives and that recovery executes no additional tools or invoice writes.

**Result:** Live Claude SDK 0.2.110 with claude-sonnet-4-6 and SQLite: the initial run returned `error_max_turns` after recording invoice-1042. Its stored result reported one audit entry, and continuation answered from that result. The audit log still contained exactly one entry.

---

### subagent_checkpoints.py

**Status:** PASS

**Description:** Delegates CSV analysis to a sales analyst subagent, checks that nested tool results have no checkpoint markers, then forks from the top-level Agent result without re-running the analysis.

**Result:** Live Claude SDK 0.2.110 with claude-sonnet-4-6 and SQLite: the parent result at message 3 was a checkpoint; nested results at messages 5 and 7 were excluded. The branch recalled 3 rows and a total of 400 without new tool calls.

---

### recover_failed_tool_run.py --stream

**Status:** PASS

**Description:** Repeats the invoice-recovery scenario with streamed events and a final `RunOutput`. Checks that the terminal RunError retains the completed tool checkpoint for continuation.

**Result:** Live Claude SDK 0.2.110: streamed run ended with `error_max_turns`, preserved the result at message 3, and recovered successfully. No additional tools ran and the audit log contained exactly one invoice entry.

---

## 2026-10-11 release acceptance

Framework source: `9e1f77f52a9bb16ee5dde3ccff9fa2491e86db5f`. Python 3.12, Claude SDK 0.2.165, Codex SDK 0.162.1. Claude uses `claude-sonnet-5-5` with API-key authentication; Codex uses `gpt-5.6-luna`. Separate native homes and working directories per example. Cookbook configuration updates in this batch use typed options and remove incidental run limits; explicit limits remain in limit/recovery demonstrations.

### continue_finished_run.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 12.4 seconds.

---
### fork_from_checkpoint.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 10.5 seconds.

---
### replay_user_turn.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 12.8 seconds.

---
### background_continue.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 10.5 seconds.

---
### agentos_api.py --verify

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 13.8 seconds.

---
### recover_failed_tool_run.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 8.2 seconds.

---
### subagent_checkpoints.py

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 15.2 seconds.

---
### recover_failed_tool_run.py --stream

**Status:** PASS

**Description:** Executed the cookbook with real SDK calls and its assertions.

**Result:** Exit 0 in 7.7 seconds.

---
