# Storage checks for `cookbook/10_storage/03_databases/firestore`

## 28 December 2026

### firestore_for_agent.py, firestore_for_team.py, firestore_for_workflow.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used a simulated Firestore client.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. The Firestore adapter used an in-memory client with simulated index setup. The six sessions were retrieved without Google Cloud access. Index creation and permissions remain unverified.

### firestore_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/firestore/firestore_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### firestore_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/firestore/firestore_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### firestore_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/firestore/firestore_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. SQLite replaced Firestore. The optional SDK was unavailable. Constructor arguments were checked against the adapter source. Model replies were simulated wherever needed.

### firestore_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from Firestore.

**Result:** The saved session contained two runs.

### firestore_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Used an in-process substitute for the service client. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
