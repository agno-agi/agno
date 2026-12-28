# Team learning test log

## 28 December 2026 · Compare team learning stores

**PASS** Exercised all ten scripts with scripted models in both interpreters. Verified profile and memory recall, planning turns, project facts, decision logs, preferences, isolated failures and lookup in a temporary LanceDB index. Checked missing PostgreSQL configuration and the async dialect. The async replay substituted temporary SQLite. No live PostgreSQL or provider requests.

## 27 December 2026 · Offline replay

**PASS** · All 10 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 25 December 2026 · Team knowledge and learning

Development and demo interpreters imported each listed script in a fresh process without credentials or working-directory changes. The nine learning scripts with database storage ran twice each with real Agno tools and simulated OpenAI Responses traffic. Each surfaced an injected model failure. Example 05 ran twice with a real temporary LanceDB index, fixed embeddings and scripted model replies. The demo interpreter used the development environment's installed LanceDB packages for example 05. PostgreSQL operations used an async SQLite substitute. External calls were blocked. Live provider decisions, service behavior and billing remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [team_always_learn.py](team_always_learn.py) | PASS (offline) | Both profile and memory extraction ran. The second session received Alice's name and preference for short code examples. |
| [team_configured_learning.py](team_configured_learning.py) | PASS (offline) | The team called the memory tool once. The new session saw Bob and the hiring target without the first session's summary. |
| [team_entity_memory.py](team_entity_memory.py) | PASS (offline) | The second request included Dave's name from the saved project. A second tool call recorded the scope change. |
| [team_session_planning.py](team_session_planning.py) | PASS (offline) | Three session updates persisted. The final prompt included the staging result and the final saved progress included the review result. |
| [team_learned_knowledge.py](team_learned_knowledge.py) | PASS (offline) | Two saved practices reached both engineers in a third session. A temporary LanceDB table handled retrieval. |
| [team_decision_log.py](team_decision_log.py) | PASS (offline) | Both decisions and alternatives were saved. The second prompt included the first decision. |
| [team_user_profile.py](team_user_profile.py) | PASS (offline) | Profile extraction ran and the second prompt included Marcus Lee and the preferred name. |
| [team_user_memory.py](team_user_memory.py) | PASS (offline) | The follow-up prompt received the high acquisition cost observation from the memory store. |
| [team_async_learning.py](team_async_learning.py) | PASS (offline) | A missing URL stopped the script. A real async PostgreSQL engine was constructed without connecting. With an async SQLite substitute, profile recall included Lee and the second session saw the diagram preference. The database closed after both runs and the injected failure. |
| [team_agentic_learning.py](team_agentic_learning.py) | PASS (offline) | The explicit memory tool ran once. The follow-up prompt included all three dates. |

## 2026-12-24 · Offline team checks

Both development and demo environments imported the examples in this check without credentials. No agents or indexes were created at import. In the development environment, an offline harness ran the scripts listed in this table twice with network access blocked, fixed embeddings and scripted model responses. Each run used a real temporary LanceDB table and removed it on exit. Live provider behavior and model decisions remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [team_learned_knowledge.py](team_learned_knowledge.py) | PASS (offline) | Three separate team sessions used the same in-memory database and temporary index. Search started empty, two saves succeeded and the launch search returned both practices to both engineers. |

Related unit tests passed.

```bash
python -m pytest -q libs/agno/tests/unit/team/test_team_learning.py
```

## Validation run 2026-02-15T00:40:43

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### team_configured_learning.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_always_learn.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_entity_memory.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_session_planning.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_decision_log.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### team_learned_knowledge.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---
