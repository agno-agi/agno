# Time Travel — Test Log

## 28 December 2026 · Compare saved messages

**PASS** Ran both scripts in each interpreter with scripted replies. The original run had five messages. The end, last user and first tool result kept five, two and four messages respectively. Moving the cut to message three kept two and dropped the entire exchange. Both forecast branches shared the original session.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### continue_from.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/18_time_travel/continue_from.py` from the repository root.

**Result:** The run saved a real local population lookup and continued from three boundaries.

---

### fork_run.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/18_time_travel/fork_run.py` from the repository root.

**Result:** The original and both forecast branches remained in a single session with three runs.

---

## 25 December 2026 · Offline replay in development and demo environments

Provider responses were simulated. External connections were blocked.

### cookbook/02_agents/18_time_travel/continue_from.py

**Status:** PASS

**Description:** Branch from the full transcript, the last user message or a specific tool result.

**Result:** The branches kept five, two and four messages respectively. The numeric cut retained the Paris result. No provider response ID was reused.

---

### cookbook/02_agents/18_time_travel/fork_run.py

**Status:** PASS

**Description:** Branch twice from a Paris forecast and keep all three runs.

**Result:** The two explicit forks kept the original parent ID. SQLite contained three runs in one session.

---

### continue_from.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `continue_from="end"`, `"last_user"`, and numeric `K` boundaries; COMPLETED runs auto-fork.

**Result:** Syntax/compile verified. Boundary resolution + pair-safe snapping are covered by unit tests in `test_unified_continue.py` (`TestTruncateHelper`, `TestTruncatePairSafety`).

---

### fork_run.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `fork=True` + a boundary to create an explicit non-destructive sibling run.

**Result:** Syntax/compile verified. Fork semantics (new run_id, lineage, non-destructive) covered by `TestForkHelper`.

---
