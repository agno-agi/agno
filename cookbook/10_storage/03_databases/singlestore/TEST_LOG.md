# Storage checks for `cookbook/10_storage/03_databases/singlestore`

## 28 December 2026

### singlestore_for_agent.py, singlestore_for_team.py, singlestore_for_workflow.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used a SingleStore constructor and SQLite for persistence.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. The SingleStore constructor used a test URL. SQLite handled storage. SingleStore operations remain unverified.

### singlestore_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/singlestore/singlestore_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### singlestore_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/singlestore/singlestore_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### singlestore_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/singlestore/singlestore_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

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

### singlestore_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the database adapter constructor and used SQLite for persisted sessions. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
