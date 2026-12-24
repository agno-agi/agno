# Storage checks for `cookbook/10_storage/postgres/async_postgres`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. Async SQLite replaced the database server for session checks. Constructor arguments were checked against installed adapters. Live connections remain unverified. Model replies were simulated wherever needed.

### async_postgres_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from PostgreSQL.

**Result:** The saved session contained two runs.

### async_postgres_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in PostgreSQL and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### async_postgres_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from PostgreSQL.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.
