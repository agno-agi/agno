# Test Log: 01_getting_started

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### full_os.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/01_getting_started/full_os.py` from the repository root.

**Result:** Served on loopback with SQLite, local Chroma and a scripted model. Discovery returned the agent, team and workflow IDs.

---

### run_over_http.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/01_getting_started/run_over_http.py` from the repository root.

**Result:** A separate client process received a regular answer, a streamed answer and a completed run ID. Both calls shared getting-started-http-session. The session list returned one match.

---

## Offline checks, 2026-12-25

Development and demo Python both passed. Imports were silent with optional SDKs hidden. Direct launches reached loopback app factories with Uvicorn intercepted. All checks ran in temporary directories with networking blocked. No live services or model calls.

### full_os.py

**Status:** PASS

**Description:** Exercised the HTTP walkthrough against the in-process server with temporary SQLite, local Chroma and scripted responses.

**Result:** Discovery, a regular response and a completed stream worked. SQLite retained two runs under one session. Chroma created its persistent store. No document upload or embedding.

---

## Earlier checks

Tested on 2026-07-24 against Agno source commit
`64129408633bb3f4837b2a09a0eb087eddbed86a`.

### full_os.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the full AgentOS server with its SQLite database,
Chroma knowledge base, agent, team, and workflow, then exercised the live
health, configuration, knowledge-configuration, and session endpoints.

**Result:** `/health` returned `200` with status `ok`. `/config` reported OS ID
`getting-started-os`, database `getting-started-db`, agent
`getting-started-agent`, team `getting-started-team`, workflow
`getting-started-workflow`, and knowledge table `agno_knowledge`.
`/knowledge/config` reported a ChromaDB backend with vector, keyword, and
hybrid search. The paired HTTP walkthrough persisted one agent session.

---

### run_over_http.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the raw `httpx` walkthrough against `full_os.py`, including
discovery, a non-streaming model run, an SSE-streaming model run, and paginated
session retrieval.

**Result:** The client discovered all three runtime components, completed both
OpenAI Responses `gpt-5.5` runs, received a terminal SSE event, and found the
persisted session `getting-started-http-session` in `/sessions`.

---
