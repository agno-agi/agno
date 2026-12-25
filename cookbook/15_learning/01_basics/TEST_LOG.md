# 01_basics test log

## 25 December 2026 · Offline learning checks

Both development and demo environments passed. Each script imported without credentials, ran twice against isolated data and stopped on a simulated provider error. OpenAI responses were scripted. For the shared knowledge lesson, SQLite and in-memory Chroma stood in for PostgreSQL and PgVector. Embeddings were synthetic. No real PostgreSQL or hybrid search was tested. These checks cover storage and control flow. Model decisions can vary.

### [1a_user_profile_always.py](1a_user_profile_always.py)

**Status:** PASS

**Description:** Introduce yourself and inspect the preferred name extracted automatically.

**Result:** Automatic extraction saved both names. The follow-up request contained the preferred name. Another user had no profile.

---

### [1b_user_profile_agentic.py](1b_user_profile_agentic.py)

**Status:** PASS

**Description:** Ask the agent to save a preferred name and inspect its tool choices.

**Result:** The scripted model called `update_profile`. The follow-up received the saved name. A different user remained empty.

---

### [2a_user_memory_always.py](2a_user_memory_always.py)

**Status:** PASS

**Description:** Use a saved preference to shape an answer in a second session.

**Result:** The extraction tool added a preference and it reached the next prompt. It was absent for another user.

---

### [2b_user_memory_agentic.py](2b_user_memory_agentic.py)

**Status:** PASS

**Description:** Ask the agent to remember a language preference and apply it later.

**Result:** The agent called `update_user_memory`, which used the memory extraction tool. A new session received the preference. Another user did not.

---

### [3a_session_context_summary.py](3a_session_context_summary.py)

**Status:** PASS

**Description:** Follow the running summary of an API design discussion.

**Result:** Three summary updates reached the same session. A separate session had no summary.

---

### [3b_session_context_planning.py](3b_session_context_planning.py)

**Status:** PASS

**Description:** Check off deployment steps and inspect how the saved plan changes.

**Result:** The plan retained all three tasks and recorded two completed steps. A separate session had no plan.

---

### [4_learned_knowledge.py](4_learned_knowledge.py)

**Status:** PASS

**Description:** Save an engineering lesson that another user can retrieve with PgVector.

**Result:** Two synthetic users shared one saved transfer cost lesson. The second searched for it and received the text.

---

### [5_entity_memory.py](5_entity_memory.py)

**Status:** PASS

**Description:** Track a company and its CTO, then recall them in a fresh session.

**Result:** The first run saved the CTO via `remember_about`. The next session recalled the fact. An unrelated namespace was empty.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [1a_user_profile_always.py](1a_user_profile_always.py)

**PASS** Automatic extraction offered the profile update tool.

### [1b_user_profile_agentic.py](1b_user_profile_agentic.py)

**PASS** Both turns exposed the profile update tool.

### [2a_user_memory_always.py](2a_user_memory_always.py)

**PASS** Saved a preference using the bound memory tool.

### [2b_user_memory_agentic.py](2b_user_memory_agentic.py)

**PASS** Both turns exposed the user memory tool.

### [3a_session_context_summary.py](3a_session_context_summary.py)

**PASS** Saved the session summary three times.

### [3b_session_context_planning.py](3b_session_context_planning.py)

**PASS** The plan updates exposed the session context tool.

### [4_learned_knowledge.py](4_learned_knowledge.py)

**PASS** Search and save tools reached both turns with a vector store substitute.

### [5_entity_memory.py](5_entity_memory.py)

**PASS** Both turns exposed all four entity tools.

### [6_extraction_limits.py](6_extraction_limits.py)

**PASS** The conversation triggered profile and memory extraction. The fixture did not exhaust either limit.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> 2026-07-25 (feat/entity-memory-revamp): 5a/5b replaced by 5_entity_memory.py -
> entity memory is AGENTIC-only on the four-tool surface. Ran live against gpt-5.5:
> PASS (Acme Corp captured with properties + CTO edge in s1; s2 answered from the
> injected block with no tool call). 6_extraction_limits.py no longer includes
> entity memory (it has no extraction pass to limit).

> Tests not yet run. Run each file and update this log.

### 1a_user_profile_always.py

**Status:** PENDING

**Description:** Run and validate `1a_user_profile_always.py` example behavior.

**Result:** Not run yet.

---

### 1b_user_profile_agentic.py

**Status:** PENDING

**Description:** Run and validate `1b_user_profile_agentic.py` example behavior.

**Result:** Not run yet.

---

### 2a_user_memory_always.py

**Status:** PENDING

**Description:** Run and validate `2a_user_memory_always.py` example behavior.

**Result:** Not run yet.

---

### 2b_user_memory_agentic.py

**Status:** PENDING

**Description:** Run and validate `2b_user_memory_agentic.py` example behavior.

**Result:** Not run yet.

---

### 3a_session_context_summary.py

**Status:** PENDING

**Description:** Run and validate `3a_session_context_summary.py` example behavior.

**Result:** Not run yet.

---

### 3b_session_context_planning.py

**Status:** PENDING

**Description:** Run and validate `3b_session_context_planning.py` example behavior.

**Result:** Not run yet.

---

### 4_learned_knowledge.py

**Status:** PENDING

**Description:** Run and validate `4_learned_knowledge.py` example behavior.

**Result:** Not run yet.

---

### 5_entity_memory.py

**Status:** PASS

**Description:** The four entity tools; capture in one session, recall in a fresh one.

**Result:** Run live 2026-07-25 (gpt-5.5): Acme Corp captured with properties and the CTO
edge in s1; s2 answered from the injected block with no tool call.

---

### 6_extraction_limits.py

**Status:** PENDING

**Description:** max_updates_per_run caps for user_profile/user_memory (entity memory
removed - it has no extraction pass to limit).

**Result:** Not re-run in this pass.

---
