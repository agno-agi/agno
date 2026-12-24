# Storage checks for `cookbook/10_storage/in_memory`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. The examples used the in-memory adapter. Model replies were simulated wherever needed.

### in_memory_storage_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from memory.

**Result:** The saved session contained two runs.

### in_memory_storage_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in memory and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### in_memory_storage_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from memory.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.
