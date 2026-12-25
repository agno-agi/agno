# Team Fork Session — Test Log

### 01_fork_session.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/26_fork_session/01_fork_session.py` in the development and demo environments with isolated SQLite state and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** The branch saw both forecasts. The original had two team runs and both descendants had three. All eight team run IDs were distinct. The second copy retained original per-run lineage. Copied member rows still pointed to the original team run IDs. The direct-answer case also inherited the two replies. Initial, member and continuation errors surfaced. Live model behavior and costs remain unverified.

---

## Earlier checks

### 01_fork_session.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `team.fork_session()` / `afork_session()` and `forked_from_session_id` lineage across nested forks.

**Result:** Syntax/compile verified. Session-fork behavior covered by `test_team_checkpointing.py` (`TestTeamRunOutputLineage`, fork tests).

---
