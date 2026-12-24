# Storage checks for `cookbook/10_storage/singlestore`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. SQLite replaced the database server for session checks. Constructor arguments were checked against installed adapters. Live connections remain unverified. Model replies were simulated wherever needed.

### singlestore_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from SingleStore.

**Result:** The saved session contained two runs.

### singlestore_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in SingleStore and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.
