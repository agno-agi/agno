# TypeSafe test log

## 2026-12-28 · Decision requests

**PASS** — Used both development and demo interpreters. Verified request construction and result handling with scripted HTTP responses. No live service calls.

- [basic.py](basic.py) sent three questions together and printed the urgency, team, severity and token count.
- [async_basic.py](async_basic.py) sent three requests and printed the billing, technical and sales decisions in input order.
- [agent_triage.py](agent_triage.py) returned the typed ticket and decisions with one request on each of the sync and async paths.
- [self_hosted.py](self_hosted.py) sent a single question to the loopback System One endpoint without authentication and printed the simulated probability. No server was started.

### [agent_with_guardrail.py](agent_with_guardrail.py) · 2026-12-28

**Status:** PASS in the development and demo interpreters with simulated Jev replies.

**Description:** Decision agent with a pre-hook guardrail and SQLite storage, three posts in one session, against a local mock.

**Result:** Two posts completed, the empty post was blocked by the guardrail with status ERROR, and all three runs were stored in the session. Only two requests reached the model. The temporary database directory was removed. Repeated runs each started with an empty session. No live requests.

---
