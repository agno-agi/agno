# Checkpointing & Crash Recovery — Test Log

## 28 December 2026 · Inspect and resume a saved run

**PASS** Both interpreters recovered a tool result from a temporary SQLite file after a worker exited with code 70. The departure board failure was stored and a separate interrupted run resumed. In-process AgentOS requests returned a checkpoint and continued it as a new run without changing the original timeline. Replies were scripted.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### tool_error_persistence.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/16_checkpointing/tool_error_persistence.py` from the repository root.

**Result:** The simulated tool error survived storage. The separate model outage resumed to a completed run.

---

### checkpoint_endpoints.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/16_checkpointing/checkpoint_endpoints.py` from the repository root.

**Result:** In-process requests created a run, retrieved a timeline and snapshot, and continued from the earlier boundary. The parent timeline stayed unchanged.

---

### crash_recovery.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/16_checkpointing/crash_recovery.py` from the repository root.

**Result:** A child process exited with code 70 after persisting the tool result. A fresh agent recovered the delivery run from SQLite.

---

## 25 December 2026 · Offline replay in development and demo environments

Provider responses were simulated. External connections were blocked.

### cookbook/02_agents/16_checkpointing/crash_recovery.py

**Status:** PASS

**Description:** Stop a child process after a tool checkpoint and complete the same run from SQLite.

**Result:** A real child exited with code 70 after the tool checkpoint. A fresh agent completed delivery using the saved parcel result. A missing lookup failed clearly and both temporary directories were removed.

---

### tool_error_persistence.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/02_agents/16_checkpointing/tool_error_persistence.py`. Read the saved tool error, stop a second run before a model reply and recover the platform question from SQLite.

**Result:** Both environments ran twice with simulated model replies. The failed tool message survived. The retry received the saved question and completed the same run ID. Separate HTTP 400 checks stopped on both the initial inquiry and the retry. A skipped lookup produced a clear message. No real keys or services were used.

---

## Earlier checks

### crash_recovery.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** Cancels an in-flight run to simulate a crash, then resumes via `/continue`.

**Result:** Syntax/compile verified. Not executed in this environment (needs a live model). The `asyncio.sleep(5.0)` crash window is empirically tuned and may need adjustment on slower machines.

---

### tool_error_persistence.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** Tool-exception (caught) vs model-call failure (escapes, flushed to ERROR row), then `/continue` retry.

**Result:** Syntax/compile verified. Scenario B mutates `OPENAI_API_KEY` to force an auth error and restores it in a `finally` block.

---

### checkpoint_endpoints.py

**Status:** PASS offline on 24 December 2026

**Description:** Ran the [server and checkpoint requests](README.md#inspect-and-continue-a-run) with a scripted model on isolated loopback ports and a temporary SQLite database. External sockets were blocked.

**Result:** Two runs completed across a restart. The earlier snapshot contained six messages with three local tool calls. Continuing from that boundary produced a new run with the expected parent ID and index. The original timeline stayed intact after continuation and restart. No live model was called.
