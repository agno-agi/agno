# Storage checks for `cookbook/10_storage/sqlite/async_sqlite`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. The examples used real async SQLite files. A forced agent failure propagated to the caller. Model replies were simulated wherever needed.

### async_sqlite_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from SQLite.

**Result:** The saved session contained two runs.

### async_sqlite_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in SQLite and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### async_sqlite_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from SQLite.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.
