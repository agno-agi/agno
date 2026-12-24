# 02_user_profile test log

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [01_always_extraction.py](01_always_extraction.py)

**PASS** Saved four fixture profile updates.

### [02_agentic_mode.py](02_agentic_mode.py)

**PASS** Used the profile tool on three turns.

### [03_custom_schema.py](03_custom_schema.py)

**PASS** The custom schema initialized and the extraction requests offered the profile tool.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tests not yet run. Run each file and update this log.

### 01_always_extraction.py

**Status:** PENDING

**Description:** Run and validate `01_always_extraction.py` example behavior.

**Result:** Not run yet.

---

### 02_agentic_mode.py

**Status:** PENDING

**Description:** Run and validate `02_agentic_mode.py` example behavior.

**Result:** Not run yet.

---

### 03_custom_schema.py

**Status:** PENDING

**Description:** Run and validate `03_custom_schema.py` example behavior.

**Result:** Not run yet.

---
