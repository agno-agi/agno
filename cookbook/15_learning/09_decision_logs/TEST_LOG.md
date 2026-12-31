# 09_decision_logs test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### log_decision.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/09_decision_logs/log_decision.py` offline.

**Result:** Completed the scripted conversation. Live tool selection and extraction quality remain unverified.

---

### record_outcomes.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/09_decision_logs/record_outcomes.py` offline.

**Result:** Recorded and retrieved an outcome. Checked a skipped decision and a rejected model request.

---

## 25 December 2026 · Offline learning checks

Both development and demo environments passed. Each script imported without credentials, ran twice against isolated data and stopped on a simulated provider error. OpenAI responses were scripted. Tests used real SQLite in temporary folders. These checks cover storage and control flow. Model decisions can vary.

### [record_outcomes.py](record_outcomes.py)

**Status:** PASS

**Description:** Record an engineering decision and attach its outcome in a second session.

**Result:** The model logged a decision, found its generated ID and recorded the outcome. A fresh agent ID separated reruns. A skipped log was visible.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [log_decision.py](log_decision.py)

**PASS** The decision tool returned a saved decision ID.

### [record_outcomes.py](record_outcomes.py)

**PASS** Both sessions exposed the search and outcome tools. No outcome was simulated.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

> Tested 2026-07-25 against gpt-5.5 (OpenAIResponses), branch feat/entity-memory-revamp.
> Decision logging is AGENTIC-only in 2.8.4; the old 02_decision_log_always.py showcased
> the deleted contentless-row extraction and is replaced by record_outcomes.py.

### record_outcomes.py

**Status:** PASS

**Description:** log_decision in one session, record_outcome in a later one.

**Result:** The Postgres-vs-DynamoDB recommendation was logged with full reasoning; the
follow-up session searched, found the decision id and recorded outcome "migration went
smoothly" with quality good. Honest note: on the first run the agent logged a meta-decision
asking for the id instead of searching - the instructions now say search first, never ask
for an id, and the re-run recorded the outcome correctly.

---
