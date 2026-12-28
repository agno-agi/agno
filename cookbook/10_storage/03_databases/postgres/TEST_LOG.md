# Storage checks for `cookbook/10_storage/03_databases/postgres`

## 28 December 2026

### async_postgres_for_agent.py, async_postgres_for_team.py, async_postgres_for_workflow.py, postgres_for_agent.py, postgres_for_team.py, postgres_for_workflow.py, shared_engine.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used PostgreSQL constructors and SQLite for sync and async persistence. The shared engine check used the PostgreSQL engine directly without opening a connection.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. A fresh PostgreSQL 18.1 database on loopback stored and returned each session. A separate SQL query verified the IDs.

### postgres_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/postgres/postgres_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### postgres_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/postgres/postgres_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### postgres_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/postgres/postgres_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. SQLite replaced the database server for session checks. Constructor arguments were checked against installed adapters. Live connections remain unverified. Model replies were simulated wherever needed.

### postgres_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from PostgreSQL.

**Result:** The saved session contained two runs.

### postgres_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in PostgreSQL and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### postgres_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from PostgreSQL.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.

### shared_engine.py

**Status:** PASS (offline)

**Description:** Share a PostgreSQL engine with a filesystem without opening a connection.

**Result:** Both adapters shared one SQLAlchemy engine. No database connection was opened.

## Earlier versions

These results describe previous scripts and configurations.

### shared_engine.py

**Status:** PASS

**Description:** Ran `cookbook/10_storage/03_databases/postgres/shared_engine.py` with a
local `postgres://` URL and a query parameter.

**Result:** The filesystem and PostgreSQL adapter shared one engine without
opening a database connection.

---

### postgres_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Verify the TablePlus guide uses the right PostgreSQL defaults and shows a fresh session ID.

**Result:** Constructed the PostgreSQL adapter and checked the ai schema and agno_sessions table. Each of two runs used a SQLite stand-in and simulated replies. Both printed distinct session IDs and two saved runs. No live PostgreSQL or TablePlus check in this replay. Verified with the development and demo interpreters with external connections blocked.

---

### postgres_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the database adapter constructor and used SQLite for persisted sessions. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---

## Async checks

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. A fresh PostgreSQL 18.1 database on loopback stored and returned each session. A separate SQL query verified the IDs.

### async_postgres_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/postgres/async_postgres_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### async_postgres_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/postgres/async_postgres_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### async_postgres_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/postgres/async_postgres_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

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

### async_postgres_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the database adapter constructor and used SQLite for persisted sessions. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
