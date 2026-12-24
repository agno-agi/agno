# Storage checks for `cookbook/10_storage/gcs`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. GcsJsonDb wrote and read simulated blobs. A second run with SQLite covered the session logic. Model replies were simulated wherever needed.

### gcs_json_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from Google Cloud Storage.

**Result:** The saved session contained two runs.
