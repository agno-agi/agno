# Learning test log

## 28 December 2026 · Offline execution

**Status:** PASS (39 scripts)

**Description:** Exercised each entry point with local fixtures. Eleven examples ran twice with scripted model transports and an injected failure. The quickstart stored and recalled a profile, a preference and a shared lesson. The two-user comparison ran without model calls.

**Result:** Checked learning across sessions, isolation by user, the possibility of a save before confirmation, decision outcomes and the AgentOS routes. The first server fixture blocked a telemetry lookup. The rerun stubbed launch telemetry and verified the local routes. These checks used temporary SQLite, local Chroma and simulated model and embedding responses. Live providers, web search and PostgreSQL remain unverified for this revision.

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

**PASS** All 39 scripts imported in both the demo and scoped environments without creating database files. All 39 entry points completed with the substitutions above. The in-memory shorthand example also ran directly without a key or fixture. The first quickstart is unchanged from the previously tested version.

**PASS** In an isolated copy, compiled the requirements offline and ran `setup_venv.sh` twice. The dependency check passed for 117 packages. Both setup scripts passed shell syntax checks. Ruff formatting, lint, import order and the recursive cookbook pattern check passed.

### Results by folder

- [00_quickstart](00_quickstart/TEST_LOG.md)
- [01_basics](01_basics/TEST_LOG.md)
- [02_user_profile](02_user_profile/TEST_LOG.md)
- [03_session_context](03_session_context/TEST_LOG.md)
- [04_entity_memory](04_entity_memory/TEST_LOG.md)
- [05_learned_knowledge](05_learned_knowledge/TEST_LOG.md)
- [06_variations](06_variations/TEST_LOG.md)
- [07_patterns](07_patterns/TEST_LOG.md)
- [08_custom_stores](08_custom_stores/TEST_LOG.md)
- [09_decision_logs](09_decision_logs/TEST_LOG.md)
- [10_agent_os](10_agent_os/TEST_LOG.md)
- [11_composition](11_composition/TEST_LOG.md)

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

Last updated: 2026-06-12

## 2026-06-12: Cookbook refresh and AgentOS demo

Changes in this pass:
1. Unified all examples on `gpt-5.5` (was `gpt-5.2`, plus two `OpenAIChat`/`gpt-5.6-luna` stragglers in `09_decision_logs/`)
2. Bumped the Claude quick test to `claude-sonnet-4-6`
3. README: complete structure tree (was missing 4 folders), added Decision Log store section, added "View Learnings in AgentOS" section
4. Added `10_agent_os/`: AgentOS demo with all six learning stores enabled on Postgres + pgvector, a seed script, and the Learning UI walkthrough

Verified in this pass:

### 10_agent_os (ops_assistant.py / serve.py)

**Status:** PASS

**Description:** Imported the demo agent against Postgres + pgvector, confirmed all six stores initialize (user_profile, user_memory, session_context, entity_memory, learned_knowledge, decision_log), built the AgentOS app, and exercised GET /learnings, GET /learnings/users, and learning_type filtering with a FastAPI TestClient.

**Result:** App builds and the /learnings endpoints respond with paginated results.

---

### Model unification (all folders)

**Status:** PENDING (live re-run)

**Description:** Model id swap is mechanical; imports verified. Live extraction runs with gpt-5.5 still need a full pass (requires OPENAI_API_KEY and the pgvector container for Postgres-based examples).

---

## 2026-01-27: Previous full pass

## Test Environment
- Database: PostgreSQL with PgVector at localhost:5532
- Python: `.venvs/demo/bin/python`
- Model: gpt-5.2 (OpenAI)

---

## Priority 1: Directly Affected by Recent Changes

### 05_learned_knowledge/save_and_search.py

**Status:** PASS

**Description:** Tests AGENTIC mode for LearnedKnowledgeStore with the restructured prompt (Rules 1-4 consolidated in CRITICAL RULES section).

**Result:** Agent correctly:
- Searched before answering substantive questions (Rule 1)
- Saved team goal when user said "we're trying to reduce cloud egress costs" (Rule 4)
- Retrieved and applied learnings in subsequent session

---

### 05_learned_knowledge/confirm_before_saving.py

**Status:** PASS

**Description:** Tests PROPOSE mode where agent proposes learnings for user approval before saving.

**Result:** Agent correctly:
- Proposed a learning with title/context/insight format (no emoji - fix verified)
- Did NOT save when user said "No, don't save that"
- Searched for existing learnings

---

### 00_quickstart/compare_users.py

**Status:** PASS

**Description:** Tests the `learning=True` shorthand which now enables both UserProfile and UserMemory stores by default.

**Result:**
- LearningMachine created with both stores: `['user_profile', 'user_memory']`
- UserProfileStore extracted: Name "Charlie Brown", Preferred Name "Chuck"
- UserMemoryStore extracted: "User's name is Charlie Brown; friends call him Chuck"
- Session 2 correctly recalled "Chuck"

---

## Priority 2: Smoke Tests

### 00_quickstart/always_learn.py

**Status:** PASS

**Description:** Basic ALWAYS mode learning with automatic extraction.

**Result:** Agent learned user info (Alice, Anthropic research scientist, prefers concise responses) and recalled it in session 2.

---

### 00_quickstart/agentic_learn.py

**Status:** PASS

**Description:** Basic AGENTIC mode where agent has tools to update memory.

**Result:** Agent used `update_user_memory` tool and correctly recalled user info.

---

### 00_quickstart/share_a_lesson.py

**Status:** PASS

**Description:** Tests learned knowledge sharing across users.

**Result:**
- User 1 saved "reduce cloud egress costs" goal
- User 2 received advice that incorporated the egress cost consideration ("Given your org goal to reduce egress costs, this should be a top discriminator")

---

## Priority 3: User Profile/Memory

### 01_basics/user_profile_always.py

**Status:** PASS

**Description:** UserProfileStore with ALWAYS mode extraction.

**Result:** Extracted profile (Alice Chen / Ali) and recalled correctly in session 2.

---

### 01_basics/user_memory_always.py

**Status:** PASS

**Description:** UserMemoryStore with ALWAYS mode extraction.

**Result:** Extracted memories about user's work and preferences, applied them in session 2 response.

---

## Priority 4: Other Stores

### 01_basics/session_context_summary.py

**Status:** PASS

**Description:** SessionContextStore tracking conversation state.

**Result:** Maintained session summary across turns, correctly summarized the API design discussion when asked "What did we decide?"

---

### 01_basics/shared_knowledge.py

**Status:** PASS

**Description:** Basic LearnedKnowledgeStore functionality.

**Result:** Agent searched learnings, incorporated egress cost goal into cloud provider recommendations.

---

## Summary

| Category | Tests | Passed | Failed |
|----------|-------|--------|--------|
| Priority 1 (Recent Changes) | 3 | 3 | 0 |
| Priority 2 (Smoke Tests) | 3 | 3 | 0 |
| Priority 3 (User Profile/Memory) | 2 | 2 | 0 |
| Priority 4 (Other Stores) | 2 | 2 | 0 |
| **Total** | **10** | **10** | **0** |

All tests passing after the following changes:
1. `learning=True` now enables both `user_profile` and `user_memory` by default
2. LearnedKnowledgeStore prompt restructured with Rules 1-4 in CRITICAL RULES section
3. Added Rule 3 (explicit save requests) and Rule 4 (org goals/constraints/policies)
4. Removed emoji from PROPOSE mode
5. Fixed `learning_saved` state reset bug
6. Simplified tool docstrings (removed redundant "when to save" criteria)
7. Updated extraction prompt with clearer two-category structure
