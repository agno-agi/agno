# Agent UI checks

## 28 December 2026 · Two local agents

**PASS** agentos.py started through an intercepted loopback launcher. In-process discovery returned 401 with an inherited JWT verification key. In a clean shell both agent IDs appeared. The UI origin received the expected CORS header, and a different origin did not. No web or price request was sent.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### agentos.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_ui/agentos.py` from the repository root.

**Result:** Two in-process AgentOS replays checked both agent IDs, the local UI origin and an unrelated origin, a web lookup and follow-up, and a price request under the same session ID. Only the web follow-up used the earlier conversation. The server entry point selected loopback port 7777. The browser UI was not run.

---
