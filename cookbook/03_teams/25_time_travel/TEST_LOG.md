# Team Time Travel — Test Log

### 01_continue_from.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/25_time_travel/01_continue_from.py` in the development and demo environments with isolated SQLite state and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** The three continuations retained five, two and four messages in the fixture. Only the end retained the original answer. The numeric case kept the Paris result. The session contained four team runs and three member runs. A skipped lookup stopped the example. Initial, member and continuation errors surfaced. Live model behavior and costs remain unverified.

---

### 02_fork_run.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/25_time_travel/02_fork_run.py` in the development and demo environments with isolated SQLite state and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** The new request retained the Paris question without its prior lookup or answer. The weather member ran again, with separate parent IDs for both delegations. Direct responses also produced two branches. Initial, member and continuation errors surfaced. Live model behavior and costs remain unverified.

---

## Earlier checks

### 01_continue_from.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `continue_from="end"`, `"last_user"`, and numeric `K` boundaries; COMPLETED team runs auto-fork.

**Result:** Syntax/compile verified. Boundary + pair-safe snapping covered by `test_team_checkpointing.py` (`TestTeamTruncate`).

---

### 02_fork_run.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `fork=True` + `continue_from="last_user"` for an explicit non-destructive sibling team run.

**Result:** Syntax/compile verified. Fork semantics (deep-copy, lineage, members not re-parented) covered by `TestTeamFork`.

---
