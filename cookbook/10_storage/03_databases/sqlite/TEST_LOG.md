# Storage checks for `cookbook/10_storage/03_databases/sqlite`

## 28 December 2026

### async_sqlite_for_agent.py, async_sqlite_for_team.py, async_sqlite_for_workflow.py, sqlite_for_agent.py, sqlite_for_team.py, sqlite_for_workflow.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used temporary SQLite databases with sync and async drivers.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. SQLite wrote to a temporary directory.

### sqlite_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/sqlite/sqlite_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### sqlite_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/sqlite/sqlite_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### sqlite_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/sqlite/sqlite_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. The examples used real SQLite files. Forced agent and team failures propagated to the caller. Model replies were simulated wherever needed.

### sqlite_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from SQLite.

**Result:** The saved session contained two runs.

### sqlite_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in SQLite and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### sqlite_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from SQLite.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.

### sqlite_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Used the local store. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---

## Async checks

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. SQLite wrote to a temporary directory.

### async_sqlite_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/sqlite/async_sqlite_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### async_sqlite_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/sqlite/async_sqlite_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### async_sqlite_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/sqlite/async_sqlite_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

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

### async_sqlite_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Used the local store. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
