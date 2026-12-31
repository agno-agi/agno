# Tutorial checks

## 25 December 2026

Both development and demo interpreters ran these checks from temporary working directories with network guards and simulated OpenAI requests. Imports made no data directories or service calls. No external services were contacted.

### knowledge_agent.py

**Status:** PASS (offline)

**Description:** Ran the [handbook command](README.md) twice with a real persistent Chroma collection.

**Result:** One policy chunk remained. Both tool searches returned the travel policy to the answer request.

---

### product_agent.py

**Status:** PASS (offline)

**Description:** Ran the [load, api and mcp modes](README.md) through in-process AgentOS. HTTP fixtures supplied two revisions of the Markdown guide. Uvicorn startup arguments were captured.

**Result:** Reloading left one current chunk. Requests without a key or with an invalid key returned 401. A second app reused the SQLite session. Two JSON requests, one stream and one MCP tool call produced four stored runs and traces. Only ask_product_agent was advertised. Missing setup stopped startup. No listener, remote page, external client or UI was tested.

---
