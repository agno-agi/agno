# 02_user_profile test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### custom_schema.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/02_user_profile/custom_schema.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### profile_tools.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/02_user_profile/profile_tools.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### update_profile.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/02_user_profile/update_profile.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

## 25 December 2026 · Offline learning checks

Both development and demo environments passed. Each script imported without credentials, ran twice against isolated data and stopped on a simulated provider error. OpenAI responses were scripted. Tests used real SQLite in temporary folders. These checks cover storage and control flow. Model decisions can vary.

### [custom_schema.py](custom_schema.py)

**Status:** PASS

**Description:** Extend a profile with a developer’s role and programming preferences.

**Result:** Two updates filled the developer fields across sessions. Recall returned the name, role, language and years. The other user had no profile.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [update_profile.py](update_profile.py)

**PASS** Saved four fixture profile updates.

### [profile_tools.py](profile_tools.py)

**PASS** Used the profile tool on three turns.

### [custom_schema.py](custom_schema.py)

**PASS** The custom schema initialized and the extraction requests offered the profile tool.
