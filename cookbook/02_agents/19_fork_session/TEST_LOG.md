# Fork Session — Test Log

## 28 December 2026 · Separate two afternoons

**PASS** Ran fork_session.py with in-memory SQLite and scripted replies in both interpreters. Checked four distinct run IDs across two sessions. The original history contained the morning plan and excluded the Osaka afternoon.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### fork_session.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/19_fork_session/fork_session.py` from the repository root.

**Result:** The original retained the morning plan without the afternoon in Osaka. The new session showed the original as parent.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### fork_session.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/19_fork_session/fork_session.py` from the repository root.

**Result:** Two invocations produced matching morning text with fresh IDs. Both requests replayed the morning plan. Only the branch contained Osaka, and only the branch named a parent.

---

### fork_session.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `fork_session()` / `afork_session()` and `forked_from_session_id` lineage across nested forks.

**Result:** Syntax/compile verified. Session-fork behavior (new session, copied runs with fresh ids, non-destructive, lineage) is covered by unit tests in `test_unified_continue.py` (`TestForkSession`).

---
