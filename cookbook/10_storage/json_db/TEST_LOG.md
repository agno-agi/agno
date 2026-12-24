# Storage checks for `cookbook/10_storage/json_db`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. The examples wrote and read real JSON files. Model replies were simulated wherever needed.

### json_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from JSON files.

**Result:** The saved session contained two runs.

### json_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in JSON files and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### json_for_workflows.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from JSON files.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.
