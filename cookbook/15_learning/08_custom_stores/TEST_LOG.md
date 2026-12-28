# 08_custom_stores test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### project_context.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/08_custom_stores/project_context.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### project_notes.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/08_custom_stores/project_notes.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [project_context.py](project_context.py)

**PASS** The custom store tracked blockers as the last topic.

### [project_notes.py](project_notes.py)

**PASS** The project tool saved three sample goals and the script printed them from SQLite.
