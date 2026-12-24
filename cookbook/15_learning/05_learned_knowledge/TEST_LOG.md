# 05_learned_knowledge test log

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [01_agentic_mode.py](01_agentic_mode.py)

**PASS** Three requests exposed search and save tools with vector search stubbed.

### [02_propose_mode.py](02_propose_mode.py)

**PASS** All four turns ran. A live model’s confirmation behavior remains unverified.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tests not yet run. Run each file and update this log.

### 01_agentic_mode.py

**Status:** PENDING

**Description:** Run and validate `01_agentic_mode.py` example behavior.

**Result:** Not run yet.

---

### 02_propose_mode.py

**Status:** PENDING

**Description:** Run and validate `02_propose_mode.py` example behavior.

**Result:** Not run yet.

---
