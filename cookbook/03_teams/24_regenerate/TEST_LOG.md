# Team Regenerate — Test Log

### 01_regenerate.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/03_teams/24_regenerate/01_regenerate.py` in the development and demo environments with isolated SQLite state and simulated OpenAI responses. Importing the script required no credentials and created no files.

**Result:** The revised request included the weather and population results and omitted the original answer. The two member rows retained the original parent ID. The source became REGENERATED and the revision COMPLETED. A direct answer without delegation also regenerated. Initial, member and continuation errors surfaced. Live model behavior and costs remain unverified.

---

## Earlier checks

### 01_regenerate.py

**Status:** NOT RUN (requires OPENAI_API_KEY)

**Description:** `team.continue_run(regenerate=True)` — new run_id, fresh metrics, original team and members untouched.

**Result:** Syntax/compile verified. Regenerate sugar + member-handling are covered by `test_team_checkpointing.py` (`TestRegenerateSugarNormalization`, `TestTeamRegenerateSugar`).

---
