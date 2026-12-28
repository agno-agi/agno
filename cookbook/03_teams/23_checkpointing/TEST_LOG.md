# Team Checkpointing & Crash Recovery — Test Log

## 28 December 2026 · Recover saved work

**PASS** Verified recovery after a local worker exit, a saved tool error and a scripted model outage. The in-process API returned a timeline and snapshot. Continuing an earlier checkpoint left the source timeline intact. Used temporary SQLite and scripted responses.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### tool_error_persistence.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/23_checkpointing/tool_error_persistence.py` from the repository root.

**Result:** A tool failure was stored, a simulated provider outage interrupted the next question and the resumed SQLite session finished successfully.

---

### checkpoint_endpoints.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/23_checkpointing/checkpoint_endpoints.py` from the repository root.

**Result:** Used the application in process to create a run, read its timeline and snapshot, and continue from the earlier boundary. The new run referenced the original ID and message index. The original timeline was unchanged.

---

### crash_recovery.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/23_checkpointing/crash_recovery.py` from the repository root.

**Result:** The interrupted worker left a running checkpoint. Recovery, missing checkpoint and timeout cases passed.

---

### crash_recovery.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/23_checkpointing/crash_recovery.py` in the development and demo environments with isolated SQLite state and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** An isolated child stopped after saving the delegation result for parcel 42. A fresh team read the running checkpoint, resumed tracking in place and completed with one model request using the saved result. A skipped delegation, a member error and a simulated timeout prevented continuation. All temporary directories were removed. Live model behavior and costs remain unverified.

---

### tool_error_persistence.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/03_teams/23_checkpointing/tool_error_persistence.py`. Read the saved tool error, stop a second run before a model reply and recover the platform question from SQLite.

**Result:** Both environments ran twice with simulated model replies. The failed tool message survived. The retry received the saved question and completed the same run ID. Separate HTTP 400 checks stopped on both the initial inquiry and the retry. A skipped lookup produced a clear message. No real keys or services were used.

---

## Earlier checks

### crash_recovery.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** Cancels an in-flight team run mid-delegation to simulate a crash, then resumes via `/continue`.

**Result:** Syntax/compile verified. Not executed (needs a live model). The `asyncio.sleep(6.0)` crash window is tuned for a single delegation + checkpoint to land first; may need adjustment on slower machines.

---

### tool_error_persistence.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** Team-level tool exception (caught) vs team model-call failure (escapes, flushed to ERROR row), then `/continue` retry.

**Result:** Syntax/compile verified. Scenario B mutates `OPENAI_API_KEY` and restores it in `finally`. The team flush helper is covered by `libs/agno/tests/unit/team/test_team_checkpointing.py` (`TestTeamFlushHelper`).

---

### checkpoint_endpoints.py

**Status:** PASS offline on 24 December 2026

**Description:** Ran the [server and checkpoint requests](README.md#inspect-and-continue-a-run) with a scripted model on isolated loopback ports and a temporary SQLite database. External sockets were blocked.

**Result:** Two runs completed across a restart. The earlier snapshot contained four messages with a delegation. Continuing from that boundary produced a new run with the expected parent ID and index. The original timeline stayed intact after continuation and restart. No live model was called.
