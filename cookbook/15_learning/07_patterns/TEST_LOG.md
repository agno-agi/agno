# 07_patterns test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### personal_assistant.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/07_patterns/personal_assistant.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### research_assistant.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/07_patterns/research_assistant.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### support_agent.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/07_patterns/support_agent.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [personal_assistant.py](personal_assistant.py)

**PASS** Session, memory and entity tools reached the conversation and extraction requests.

### [research_assistant.py](research_assistant.py)

**PASS** Web search and profile tools were available. No searches ran.

### [support_agent.py](support_agent.py)

**PASS** Ticket conversations exposed shared knowledge and entity tools.
