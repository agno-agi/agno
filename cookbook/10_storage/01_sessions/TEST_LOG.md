# Storage checks for `cookbook/10_storage/01_sessions`

## 28 December 2026

Each script ran twice with simulated model replies. SQLite stored all sessions, including those normally written to PostgreSQL.

### multi_user_multi_session.py

**Status:** PASS (offline)

**Description:** Switch between two users and return to the first conversation.

**Result:** Alex had two runs and Sam had one. The return to Alex excluded Vienna.

### selecting_tables.py

**Status:** PASS (offline)

**Description:** Choose SQLite table names and inspect the tables created by a run.

**Result:** SQLite created both travel_sessions and travel_runs.

### team_history.py

**Status:** PASS (offline)

**Description:** Run this twice to append a new space fact to the same PostgreSQL team session.

**Result:** The session grew from one team run to two. The second request carried the previous conversation.

### chat_history.py

**Status:** PASS (offline)

**Description:** Compare the complete chat history with just the latest exchange.

**Result:** The full history held four messages. The latest run held two.

### session_summary.py

**Status:** PASS (offline)

**Description:** Read the summary Agno saves after two messages about a travel plan.

**Result:** The second summary was available by session ID.

### summary_limits.py

**Status:** PASS (offline)

**Description:** Compare summary input limits on identical conversations in separate sessions.

**Result:** The two windows selected two and three messages from four, respectively.

## Session readback with simulated model replies

Each example below ran twice in both the development and demo environments. SQLite wrote to a temporary directory.

### selecting_tables.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/10_storage/01_sessions/selecting_tables.py`. Inspect the SQLite schema after an agent run.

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
