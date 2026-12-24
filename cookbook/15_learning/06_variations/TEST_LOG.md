# 06_variations test log

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [01_async_user_profile.py](01_async_user_profile.py)

**PASS** Async responses and profile extraction completed.

### [02_learning_true_shorthand.py](02_learning_true_shorthand.py)

**PASS** Ran directly without mocks or keys. Charlie saw the preference for diagrams and Sam had no memories.

### [03_no_db_graceful.py](03_no_db_graceful.py)

**PASS** Both turns completed without learning tools. The missing database warning was expected.

### [04_claude_model.py](04_claude_model.py)

**PASS** The Claude fixture called the profile tool twice.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tests not yet run. Run each file and update this log.

### 01_async_user_profile.py

**Status:** PENDING

**Description:** Run and validate `01_async_user_profile.py` example behavior.

**Result:** Not run yet.

---

### 02_learning_true_shorthand.py

**Status:** PENDING

**Description:** Run and validate `02_learning_true_shorthand.py` example behavior.

**Result:** Not run yet.

---

### 03_no_db_graceful.py

**Status:** PENDING

**Description:** Run and validate `03_no_db_graceful.py` example behavior.

**Result:** Not run yet.

---

### 04_claude_model.py

**Status:** PENDING

**Description:** Run and validate `04_claude_model.py` example behavior.

**Result:** Not run yet.

---
