# Storage checks for `cookbook/10_storage/03_databases/mongo`

## 28 December 2026

### async_mongodb_for_agent.py, async_mongodb_for_team.py, async_mongodb_for_workflow.py, mongodb_for_agent.py, mongodb_for_team.py, mongodb_for_workflow.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used SQLite in place of MongoDB for both sync and async runs.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. A fresh MongoDB 8.0 server on loopback stored and returned each session. A second client verified the IDs.

### mongodb_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/mongo/mongodb_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### mongodb_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/mongo/mongodb_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### mongodb_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/mongo/mongodb_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. SQLite replaced the database server for session checks. Constructor arguments were checked against installed adapters. Live connections remain unverified. Model replies were simulated wherever needed.

### mongodb_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from MongoDB.

**Result:** The saved session contained two runs.

### mongodb_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in MongoDB and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### mongodb_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the MongoDB database name and URI, with SQLite standing in for storage. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---

## Async checks

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. A fresh MongoDB 8.0 server on loopback stored and returned each session. A second client verified the IDs.

### async_mongodb_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/mongo/async_mongodb_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### async_mongodb_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/mongo/async_mongodb_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### async_mongodb_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/mongo/async_mongodb_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. Async SQLite replaced the database server for session checks. Constructor arguments were checked against installed adapters. Live connections remain unverified. Model replies were simulated wherever needed.

### async_mongodb_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from MongoDB.

**Result:** The saved session contained two runs.

### async_mongodb_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in MongoDB and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### async_mongodb_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from MongoDB.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.

### async_mongodb_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the MongoDB database name and URI, with SQLite standing in for storage. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
