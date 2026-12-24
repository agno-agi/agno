# 07_patterns test log

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [personal_assistant.py](personal_assistant.py)

**PASS** Session, memory and entity tools reached the conversation and extraction requests.

### [research_assistant.py](research_assistant.py)

**PASS** Web search and profile tools were available. No searches ran.

### [support_agent.py](support_agent.py)

**PASS** Ticket conversations exposed shared knowledge and entity tools.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tests not yet run. Run each file and update this log.

### personal_assistant.py

**Status:** PENDING

**Description:** Run and validate `personal_assistant.py` example behavior.

**Result:** Not run yet.

---

### support_agent.py

**Status:** PENDING

**Description:** Run and validate `support_agent.py` example behavior.

**Result:** Not run yet.

---
