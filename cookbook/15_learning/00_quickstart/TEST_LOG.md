# 00_quickstart test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### agentic_learn.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/00_quickstart/agentic_learn.py` offline.

**Result:** The agent received profile and memory tools. A scripted profile update saved Ali.

---

### always_learn.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/00_quickstart/always_learn.py` offline.

**Result:** Alice's saved name and preference for concise answers reached the next session.

---

### compare_users.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/00_quickstart/compare_users.py` offline.

**Result:** The local context included the preference for diagrams only for Charlie. Sam had no memories.

---

### share_a_lesson.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/00_quickstart/share_a_lesson.py` offline.

**Result:** The first engineer saved a transfer cost lesson to local Chroma. A search returned it to the second engineer.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [always_learn.py](always_learn.py)

**PASS** Injected profile and memory updates through the bound tools. Both saved values appeared in the next session’s model input.

### [agentic_learn.py](agentic_learn.py)

**PASS** Called the profile tool with fixture data. The memory tool was also available.

### [share_a_lesson.py](share_a_lesson.py)

**PASS** Both requests exposed search and save tools with a vector store substitute.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

### always_learn.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/15_learning/00_quickstart/always_learn.py`

**Description:** Shared a name, preferred name, job and preference in one session, inspected the stores and asked a second session what it knew. Repeated with fresh SQLite databases.

**Result:** Both final runs recalled Alice Chen, Ali, her research role and her preference for concise answers. The profile showed the two names and memory included the job and preference. An earlier prompt with only a first name left the profile empty, so the example now gives both names explicitly.

---
