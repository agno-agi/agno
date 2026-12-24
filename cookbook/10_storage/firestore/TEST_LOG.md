# Storage checks for `cookbook/10_storage/firestore`

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. SQLite replaced Firestore. The optional SDK was unavailable. Constructor arguments were checked against the adapter source. Model replies were simulated wherever needed.

### firestore_for_agent.py

**Status:** PASS (offline)

**Description:** Recall a travel plan across two calls and read its session from Firestore.

**Result:** The saved session contained two runs.
