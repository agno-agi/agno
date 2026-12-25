# Storage checks for `cookbook/10_storage/mysql/async_mysql`

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. The MySQL constructor used a test URL. Async SQLite handled storage. MySQL operations remain unverified.

### async_mysql_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/mysql/async_mysql/async_mysql_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### async_mysql_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/mysql/async_mysql/async_mysql_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### async_mysql_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/mysql/async_mysql/async_mysql_for_workflow.py`. Pass structured research into the writing step.

**Result:** The second request included the research notes. The workflow saved one run.

---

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

### async_mysql_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the database adapter constructor and used SQLite for persisted sessions. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
