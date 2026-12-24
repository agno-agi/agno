# Team learning test log

## 2026-12-24 · Offline team checks

Both development and demo environments imported the examples in this check without credentials. No agents or indexes were created at import. In the development environment, an offline harness ran the scripts listed in this table twice with network access blocked, fixed embeddings and scripted model responses. Each run used a real temporary LanceDB table and removed it on exit. Live provider behavior and model decisions remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [05_team_learned_knowledge.py](05_team_learned_knowledge.py) | PASS (offline) | Three separate team sessions used the same in-memory database and temporary index. Search started empty, two saves succeeded and the launch search returned both practices to both engineers. |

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

### 02_team_configured_learning.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 01_team_always_learn.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 03_team_entity_memory.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 04_team_session_planning.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 06_team_decision_log.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### 05_team_learned_knowledge.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

