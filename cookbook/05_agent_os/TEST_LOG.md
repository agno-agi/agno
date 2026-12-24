# AgentOS test log

### basic.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/05_agent_os/basic.py`

**Description:** Started AgentOS on a temporary loopback port, checked health and configuration, then posted a question about enabling learning to `/agents/agno-assist/runs`.

**Result:** `/health` returned `ok`. `/config` listed `agno-assist`, database `hello-agent-os-db` and `gpt-6.1-terra`. The agent called `search_docs`, returned a `learning=True` example with documentation links and the server shut down cleanly.

---

## Previous run

Tested on 2026-07-24 against Agno source commit
`64129408633bb3f4837b2a09a0eb087eddbed86a`.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the AgentOS server and exercised its health and
configuration endpoints. Also connected the hosted Agno documentation MCP
server during an isolated application probe.

**Result:** `/health` returned `200` with status `ok`. `/config` reported OS ID
`hello-agent-os`, SQLite database `hello-agent-os-db`, agent `agno-assist`, and
OpenAI Responses model `gpt-5.5`. The MCP toolset exposed
`query_docs_filesystem_agno`, `search_agno`, and `submit_feedback`.

---

## Offline verification, 2026-12-24

Used the development and demo interpreters. The checks intercepted server startup and blocked outbound connections.

### basic.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/basic.py`

**Description:** Requested /config and /docs from the in-process app and checked the MCP URL.

**Result:** Discovery listed agno-assist. No remote MCP connection or agent request was made.

---
