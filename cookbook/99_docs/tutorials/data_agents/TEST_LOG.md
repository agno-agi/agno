# Tutorial checks

### approve_view.py · 25 December 2026

**Status:** PASS offline

**Description:** Ran `python cookbook/99_docs/tutorials/data_agents/approve_view.py` with temporary SQLite files and scripted model requests in both environments. Traced the actual SQL before and after the decision.

**Result:** Enter, `n` and `yes` left the view absent. Only `Y` ran the displayed statement once. It returned Pro 2 and Starter 1. A missing tool request stopped the script. No external database or live model was used.

---

## 25 December 2026

Both development and demo interpreters ran these checks from temporary working directories with network guards and simulated OpenAI requests. Imports made no data directories or service calls. No external services were contacted.

### data_agent.py

**Status:** PASS (offline)

**Description:** Ran [grounded SQL](README.md) with the PgVector adapter compiling statements against a session fixture. SQLTools used a temporary read-only SQLite warehouse with four sample rows.

**Result:** The validated rule reached the model before the SQL tool. The count was two. The test rejected writes, simulated table collisions, missing retrieval, skipped SQL and conflicting role or database settings. No PostgreSQL connection or real table cleanup occurred.

---

### serve_data_agent.py

**Status:** PASS (offline)

**Description:** Called [both serving modes](README.md) in process. SQLite stood in for PostgreSQL application storage. The test intercepted PgVector operations.

**Result:** Missing credentials stopped setup. Anonymous requests returned 401. Both authenticated modes returned two active Pro subscriptions and persisted the runs. Shared mode searched and saved one rule in the global namespace. The default omitted the shared tools. PostgreSQL permissions, live learning and external dashboards remain unverified.

---

## 25 December 2026 · Tutorial checks

### query_warehouse.py

**Status:** PASS (offline)

**Description:** Both development and demo Python ran the query twice with a temporary read-only SQLite fixture, a separate in-memory session store and scripted model tool calls.

**Result:** The real SQL toolkit listed and described the table and returned two active Pro subscriptions. Verified the PostgreSQL read-only connection option, session URL and engine cleanup. A shared role, shared database and non-PostgreSQL URL each stopped before querying. No PostgreSQL connection, grants or live model was tested.
