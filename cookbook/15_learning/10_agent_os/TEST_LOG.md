# 10_agent_os test log

## 28 December 2026 · Offline execution

Ran in isolated directories with simulated model responses. PostgreSQL and PgVector examples used SQLite and local Chroma with synthetic embeddings.

### ops_assistant.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/10_agent_os/ops_assistant.py` offline.

**Result:** The assistant initialized all six stores with substitute databases.

---

### seed_conversations.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/10_agent_os/seed_conversations.py` offline.

**Result:** Two sample users completed the conversation sequence. The printed command points to serve.py.

---

### serve.py

**Status:** PASS

**Description:** Ran `cookbook/15_learning/10_agent_os/serve.py` offline.

**Result:** An in-process app returned HTTP 200 for /config and /learnings with launch telemetry stubbed. No port was opened.

---

## 2026-12-24 · Offline checks

Ran each script in an isolated working directory with network access blocked and temporary SQLite storage. Used model response fixtures, SQLite in place of PostgreSQL, stubbed vector search and an in-process app in place of the server. No live provider, web search or vector service calls.

### [ops_assistant.py](ops_assistant.py)

**PASS** The factory printed six learning stores.

### [serve.py](serve.py)

**PASS** The in-process app returned HTTP 200 for GET /learnings. The server did not bind a port.

### [seed_conversations.py](seed_conversations.py)

**PASS** Seed conversations ran with 32 model fixture invocations including extraction.

---

## Earlier results

These runs used earlier versions. Paths reflect the current layout.

## 2026-06-12

### seed_conversations.py

**Status:** PASS

**Description:** Ran the full seed end to end with a live OPENAI_API_KEY against the pgvector container. All scripted conversations completed and every store populated: user profiles and user memories for both users, session context for all three sessions, 7 global entity memories (Postgres Cluster with 4 facts, Marcus Lee, Sarah Kim, Northwind, Vantage Labs, Design System, PostgreSQL), 4 decision logs, and 5 learned-knowledge entries in the vector table including the explicit "rehearse the cutover on a clone" rule that transfers from Alice to Ben.

**Result:** 18 rows in ai.agno_learnings across all five learning types, 5 entries in ai.learning_demo_knowledge. Knowledge transfer beat works.

---

### serve.py (live server)

**Status:** PASS

**Description:** With the server running on port 7777, exercised the full /learnings API against the seeded data: list with pagination, learning_type and user_id filters, GET /learnings/users (both users indexed), GET by deterministic identity id (user_profile_alice@vantagelabs.dev), then a full CRUD cycle on a throwaway decision_log record: POST (201, UUID id), PATCH content and metadata, DELETE (204), GET after delete (404). Seeded data unaffected.

**Result:** All endpoints respond correctly; CRUD round-trip verified.

---

### ops_assistant.py / serve.py (offline smoke)

**Status:** PASS

**Description:** Imported the demo agent against Postgres + pgvector, confirmed all six stores initialize (user_profile, user_memory, session_context, entity_memory, learned_knowledge, decision_log), built the AgentOS app, and exercised the learnings endpoints with a FastAPI TestClient.

**Result:** App builds and the /learnings endpoints respond with paginated results.

---
