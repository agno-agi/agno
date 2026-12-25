# 09_decision_logs test log

## 25 December 2026 · Offline learning checks

Both development and demo environments passed. Each script imported without credentials, ran twice against isolated data and stopped on a simulated provider error. OpenAI responses were scripted. Tests used real SQLite in temporary folders. These checks cover storage and control flow. Model decisions can vary.

### [02_record_outcomes.py](02_record_outcomes.py)

**Status:** PASS

**Description:** Record an engineering decision and attach its outcome in a second session.

**Result:** The model logged a decision, found its generated ID and recorded the outcome. A fresh agent ID separated reruns. A skipped log was visible.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [01_basic_decision_log.py](01_basic_decision_log.py)

**PASS** The decision tool returned a saved decision ID.

### [02_record_outcomes.py](02_record_outcomes.py)

**PASS** Both sessions exposed the search and outcome tools. No outcome was simulated.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tested 2026-07-25 against gpt-5.5 (OpenAIResponses), branch feat/entity-memory-revamp.
> Decision logging is AGENTIC-only in 2.8.4; the old 02_decision_log_always.py showcased
> the deleted contentless-row extraction and is replaced by 02_record_outcomes.py.

### 01_basic_decision_log.py

**Status:** PENDING

**Description:** Basic log_decision / search_decisions flow.

**Result:** Not re-run in this pass (unchanged API surface; the store default is now
AGENTIC, which this file already used implicitly through LearningMachine).

---

### 02_record_outcomes.py

**Status:** PASS

**Description:** log_decision in one session, record_outcome in a later one.

**Result:** The Postgres-vs-DynamoDB recommendation was logged with full reasoning; the
follow-up session searched, found the decision id and recorded outcome "migration went
smoothly" with quality good. Honest note: on the first run the agent logged a meta-decision
asking for the id instead of searching - the instructions now say search first, never ask
for an id, and the re-run recorded the outcome correctly.

---
