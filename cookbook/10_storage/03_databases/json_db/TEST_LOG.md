# Storage checks for `cookbook/10_storage/03_databases/json_db`

## 28 December 2026

### json_for_agent.py, json_for_team.py, json_for_workflows.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used JSON files in a temporary directory.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. JsonDb wrote and read real files under a temporary directory.

### json_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/json_db/json_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### json_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/json_db/json_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### json_for_workflows.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/json_db/json_for_workflows.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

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

### json_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Used the local store. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
