# Storage checks for `cookbook/10_storage/mysql/async_mysql`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. Async SQLite replaced the database server for session checks. Constructor arguments were checked against installed adapters. Live connections remain unverified. Model replies were simulated wherever needed.

### async_mysql_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from MySQL.

**Result:** The saved session contained two runs.

### async_mysql_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in MySQL and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### async_mysql_for_workflow.py

**Status:** PASS (offline)

**Description:** Save the output of an async blog workflow in MySQL.

**Result:** The workflow ran the simulated research and writing steps and read back its saved run.
