# 06_variations test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### async_user_profile.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/06_variations/async_user_profile.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### claude_model.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/06_variations/claude_model.py` offline.

**Result:** The Claude adapter handled both conversations and extraction using simulated responses.

---

### without_a_database.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/06_variations/without_a_database.py` offline.

**Result:** Two replies completed and the output confirmed that learning was disabled.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [async_user_profile.py](async_user_profile.py)

**PASS** Async responses and profile extraction completed.

### [compare_users.py](../00_quickstart/compare_users.py)

**PASS** Ran directly without mocks or keys. Charlie saw the preference for diagrams and Sam had no memories.

### [without_a_database.py](without_a_database.py)

**PASS** Both turns completed without learning tools. The missing database warning was expected.

### [claude_model.py](claude_model.py)

**PASS** The Claude fixture called the profile tool twice.
