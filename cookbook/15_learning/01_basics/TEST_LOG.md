# 01_basics test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### entity_memory.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/entity_memory.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### extraction_limits.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/extraction_limits.py` offline.

**Result:** The profile inherited the global limit of five. The memory store used its explicit limit of three.

---

### session_context_planning.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/session_context_planning.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### session_context_summary.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/session_context_summary.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### shared_knowledge.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/shared_knowledge.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### user_memory_agentic.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/user_memory_agentic.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### user_memory_always.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/user_memory_always.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### user_profile_agentic.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/user_profile_agentic.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

### user_profile_always.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/01_basics/user_profile_always.py` offline.

**Result:** Replayed the lesson twice, checked the saved state and verified that a rejected model request surfaced.

---

## 25 December 2026 · Offline learning checks

Both development and demo environments passed. Each script imported without credentials, ran twice against isolated data and stopped on a simulated provider error. OpenAI responses were scripted. For the shared knowledge lesson, SQLite and in-memory Chroma stood in for PostgreSQL and PgVector. Embeddings were synthetic. No real PostgreSQL or hybrid search was tested. These checks cover storage and control flow. Model decisions can vary.

### [user_profile_always.py](user_profile_always.py)

**Status:** PASS

**Description:** Introduce yourself and inspect the preferred name extracted automatically.

**Result:** Automatic extraction saved both names. The follow-up request contained the preferred name. Another user had no profile.

---

### [user_profile_agentic.py](user_profile_agentic.py)

**Status:** PASS

**Description:** Ask the agent to save a preferred name and inspect its tool choices.

**Result:** The scripted model called `update_profile`. The follow-up received the saved name. A different user remained empty.

---

### [user_memory_always.py](user_memory_always.py)

**Status:** PASS

**Description:** Use a saved preference to shape an answer in a second session.

**Result:** The extraction tool added a preference and it reached the next prompt. It was absent for another user.

---

### [user_memory_agentic.py](user_memory_agentic.py)

**Status:** PASS

**Description:** Ask the agent to remember a language preference and apply it later.

**Result:** The agent called `update_user_memory`, which used the memory extraction tool. A new session received the preference. Another user did not.

---

### [session_context_summary.py](session_context_summary.py)

**Status:** PASS

**Description:** Follow the running summary of an API design discussion.

**Result:** Three summary updates reached the same session. A separate session had no summary.

---

### [session_context_planning.py](session_context_planning.py)

**Status:** PASS

**Description:** Check off deployment steps and inspect how the saved plan changes.

**Result:** The plan retained all three tasks and recorded two completed steps. A separate session had no plan.

---

### [shared_knowledge.py](shared_knowledge.py)

**Status:** PASS

**Description:** Save an engineering lesson that another user can retrieve with PgVector.

**Result:** Two synthetic users shared one saved transfer cost lesson. The second searched for it and received the text.

---

### [entity_memory.py](entity_memory.py)

**Status:** PASS

**Description:** Track a company and its CTO, then recall them in a fresh session.

**Result:** The first run saved the CTO via `remember_about`. The next session recalled the fact. An unrelated namespace was empty.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [user_profile_always.py](user_profile_always.py)

**PASS** Automatic extraction offered the profile update tool.

### [user_profile_agentic.py](user_profile_agentic.py)

**PASS** Both turns exposed the profile update tool.

### [user_memory_always.py](user_memory_always.py)

**PASS** Saved a preference using the bound memory tool.

### [user_memory_agentic.py](user_memory_agentic.py)

**PASS** Both turns exposed the user memory tool.

### [session_context_summary.py](session_context_summary.py)

**PASS** Saved the session summary three times.

### [session_context_planning.py](session_context_planning.py)

**PASS** The plan updates exposed the session context tool.

### [shared_knowledge.py](shared_knowledge.py)

**PASS** Search and save tools reached both turns with a vector store substitute.

### [entity_memory.py](entity_memory.py)

**PASS** Both turns exposed all four entity tools.

### [extraction_limits.py](extraction_limits.py)

**PASS** The conversation triggered profile and memory extraction. The fixture did not exhaust either limit.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> 2026-07-25 (feat/entity-memory-revamp): 5a/5b replaced by entity_memory.py -
> entity memory is AGENTIC-only on the four-tool surface. Ran live against gpt-5.5:
> PASS (Acme Corp captured with properties + CTO edge in s1; s2 answered from the
> injected block with no tool call). extraction_limits.py no longer includes
> entity memory (it has no extraction pass to limit).

### entity_memory.py

**Status:** PASS

**Description:** The four entity tools; capture in one session, recall in a fresh one.

**Result:** Run live 2026-07-25 (gpt-5.5): Acme Corp captured with properties and the CTO
edge in s1; s2 answered from the injected block with no tool call.

---
