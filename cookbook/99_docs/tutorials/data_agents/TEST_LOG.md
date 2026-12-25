# Tutorial checks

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
