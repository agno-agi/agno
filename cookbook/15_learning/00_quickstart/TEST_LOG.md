# 00_quickstart test log

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [01_always_learn.py](01_always_learn.py)

**PASS** Injected profile and memory updates through the bound tools. Both saved values appeared in the next session’s model input.

### [02_agentic_learn.py](02_agentic_learn.py)

**PASS** Called the profile tool with fixture data. The memory tool was also available.

### [03_learned_knowledge.py](03_learned_knowledge.py)

**PASS** Both requests exposed search and save tools with a vector store substitute.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

### 01_always_learn.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/15_learning/00_quickstart/01_always_learn.py`

**Description:** Shared a name, preferred name, job and preference in one session, inspected the stores and asked a second session what it knew. Repeated with fresh SQLite databases.

**Result:** Both final runs recalled Alice Chen, Ali, her research role and her preference for concise answers. The profile showed the two names and memory included the job and preference. An earlier prompt with only a first name left the profile empty, so the example now gives both names explicitly.

---

### 02_agentic_learn.py

**Status:** PENDING

**Description:** Run and validate `02_agentic_learn.py` example behavior.

**Result:** Not run yet.

---

### 03_learned_knowledge.py

**Status:** PENDING

**Description:** Run and validate `03_learned_knowledge.py` example behavior.

**Result:** Not run yet.

---
