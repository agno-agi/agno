# Storage checks for `cookbook/10_storage/03_databases/valkey`

## 28 December 2026

### valkey_for_agent.py, valkey_for_team.py, valkey_for_workflow.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used a Valkey constructor and SQLite for persistence.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. The Valkey constructor received a local address with client creation intercepted. SQLite handled storage. Server behavior remains unverified.

### valkey_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/valkey/valkey_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### valkey_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/valkey/valkey_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### valkey_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/valkey/valkey_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. SQLite replaced Valkey. The optional SDK was unavailable. Constructor arguments were checked against the adapter source. Model replies were simulated wherever needed.

### valkey_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from Valkey.

**Result:** The saved session contained two runs.

### valkey_for_team.py

**Status:** PASS (offline)

**Description:** Save a structured team briefing in Valkey and read the session back.

**Result:** The team returned a structured article and read back the saved run. Live delegation was not exercised.

### valkey_for_workflow.py

**Status:** PASS (offline)

**Description:** Run a two-step content planner and read the workflow session from Valkey.

**Result:** The two Python steps produced the newsletter outline and read back one saved run without a model.

## Earlier versions

These results describe previous scripts and configurations.

### valkey_for_agent.py

**Status:** PASS

**Description:** Runs an agent backed by ValkeyDb, asks two follow-up questions with history in context, and verifies sessions are persisted via `get_sessions`.

**Result:** Agent answered both turns (correctly resolved "their" from prior turn via history); `get_sessions` reported 3 agent sessions persisted in Valkey. Re-tested after learnings/isolation additions: both turns answered, 2 sessions persisted on a fresh server.

---

### valkey_for_team.py

**Status:** PASS

**Description:** Runs a HackerNews + web-search team backed by ValkeyDb with `output_schema=Article`, and persists team/member sessions.

**Result:** Team completed and returned a valid structured `Article` (title, summary, reference_links); team session index present in Valkey. Note: the external DuckDuckGo (`ddgs`) web search intermittently failed with RemoteProtocolError/TimeoutException and was retried; total run took ~13 min. This is an upstream web-search flakiness, not a Valkey/cookbook issue. Re-tested after learnings/isolation additions: completed with a valid structured Article.

---

### valkey_for_workflow.py

**Status:** PASS

**Description:** Runs a two-step workflow (research team then content planner) using `ValkeyDb(session_table="workflow_session")`.

**Result:** Workflow completed in ~444s and produced a 4-week content plan; workflow session index (`workflow_id:content-creation-workflow`) present in Valkey. Re-tested after learnings/isolation additions: completed in ~223s with a 4-week content plan.

---

### valkey_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Checked the database adapter constructor and used SQLite for persisted sessions. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
