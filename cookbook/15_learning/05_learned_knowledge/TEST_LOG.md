# 05_learned_knowledge test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### confirm_before_saving.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/05_learned_knowledge/confirm_before_saving.py` offline.

**Result:** Tested confirmation, refusal, an early save attempt and a rejected model request.

---

### save_and_search.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/05_learned_knowledge/save_and_search.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

## 25 December 2026 · Offline learning checks

Both development and demo environments passed. Each script imported without credentials, ran twice against isolated data and stopped on a simulated provider error. OpenAI responses were scripted. For the shared knowledge lesson, SQLite and in-memory Chroma stood in for PostgreSQL and PgVector. Embeddings were synthetic. No real PostgreSQL or hybrid search was tested. These checks cover storage and control flow. Model decisions can vary.

### [confirm_before_saving.py](confirm_before_saving.py)

**Status:** PASS

**Description:** Ask the model to propose a lesson and choose whether to save it.

**Result:** Checked acceptance, default rejection and a model that saved before approval. The script shows which turn used the tool.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [save_and_search.py](save_and_search.py)

**PASS** Three requests exposed search and save tools with vector search stubbed.

### [confirm_before_saving.py](confirm_before_saving.py)

**PASS** All four turns ran. A live model’s confirmation behavior remains unverified.
