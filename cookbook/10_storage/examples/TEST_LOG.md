# Storage checks for `cookbook/10_storage/examples`

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. SQLite wrote to a temporary directory.

### selecting_tables.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/examples/selecting_tables.py`. Inspect the SQLite schema after an agent run.

**Result:** Both travel_sessions and travel_runs appeared on the first and second runs.

---

## Offline checks on 2026-12-24

Each script ran twice from a temporary directory with network access blocked. Imports ran without credentials or file writes. The examples used real SQLite files. Model replies were simulated wherever needed.

### multi_user_multi_session.py

**Status:** PASS (offline)

**Description:** Switch between two users and return to the first conversation.

**Result:** Alex had two runs and Sam had one in separate SQLite sessions.

### selecting_tables.py

**Status:** PASS (offline)

**Description:** Choose SQLite table names and inspect the tables created by a run.

**Result:** SQLite created travel_sessions and travel_runs.
