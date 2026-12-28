# Storage checks for `cookbook/10_storage/03_databases/gcs`

## 28 December 2026

### gcs_json_for_agent.py, gcs_json_for_team.py, gcs_json_for_workflow.py

**Status:** PASS (offline)

**Description:** Run each script twice with network access blocked and model responses simulated.

**Result:** Verified two agent runs, a three-run team briefing and one saved workflow run per session. Used a simulated Google Cloud Storage client.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. The GCS adapter used in-memory blobs with generation checks. Each session used a separate prefix. Bucket access remains unverified.

### gcs_json_for_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/gcs/gcs_json_for_agent.py`. Check that the second request reused the Lisbon conversation.

**Result:** The follow-up included the first turn or its response ID. The session contained two runs.

---

### gcs_json_for_team.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/gcs/gcs_json_for_team.py`. Ask the reporter to draft a briefing and the editor to check it.

**Result:** Both members ran and returned results to the leader. The article included both source links. The session contained three runs including the two member calls.

---

### gcs_json_for_workflow.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/03_databases/gcs/gcs_json_for_workflow.py`. Run both Python steps and read the workflow session.

**Result:** The newsletter included the outline. The session held one run and no model was called.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. GcsJsonDb wrote and read simulated blobs. A second run with SQLite covered the session logic. Model replies were simulated wherever needed.

### gcs_json_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from Google Cloud Storage.

**Result:** The saved session contained two runs.

### gcs_json_for_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the agent twice with simulated model replies and separate session IDs.

**Result:** Used an in-process substitute for the service client. Each session retained two runs and the follow-up included the Lisbon conversation or its response ID. Verified with the development and demo interpreters with external connections blocked.

---
