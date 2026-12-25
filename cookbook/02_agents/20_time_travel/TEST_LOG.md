# Time Travel — Test Log

## 25 December 2026 · Offline replay in development and demo environments

Provider responses were simulated. External connections were blocked.

### cookbook/02_agents/20_time_travel/01_continue_from.py

**Status:** PASS

**Description:** Branch from the full transcript, the last user message or a specific tool result.

**Result:** The branches kept five, two and four messages respectively. The numeric cut retained the Paris result. No provider response ID was reused.

---

### cookbook/02_agents/20_time_travel/02_fork_run.py

**Status:** PASS

**Description:** Branch twice from a Paris forecast and keep all three runs.

**Result:** The two explicit forks kept the original parent ID. SQLite contained three runs in one session.

---

### 01_continue_from.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `continue_from="end"`, `"last_user"`, and numeric `K` boundaries; COMPLETED runs auto-fork.

**Result:** Syntax/compile verified. Boundary resolution + pair-safe snapping are covered by unit tests in `test_unified_continue.py` (`TestTruncateHelper`, `TestTruncatePairSafety`).

---

### 02_fork_run.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `fork=True` + a boundary to create an explicit non-destructive sibling run.

**Result:** Syntax/compile verified. Fork semantics (new run_id, lineage, non-destructive) covered by `TestForkHelper`.

---
