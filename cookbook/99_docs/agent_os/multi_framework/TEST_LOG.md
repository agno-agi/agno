# Multi-framework guide test log

### claude_shipping.py · 2026-12-25

**Status:** PASS (offline)

**Description:** Ran `python cookbook/99_docs/agent_os/multi_framework/claude_shipping.py` with the Claude SDK client replaced before startup. Used the actual SDK options and result messages in development and demo, then repeated with the documented SDK version 0.2.165.

**Result:** Import without credentials created no files. The request used an empty temporary directory, disabled built-in tools and requested an object with fee and explanation. A simulated $100 order returned $0 twice. A copy with a $99 subtotal returned $5. Missing fields, unstructured text, an incorrect fee and a failed run all stopped before printing a quote. No Claude process or provider request ran.

---

### support_tools.py · 2026-12-25

**Status:** PASS offline

**Description:** Intercepted the launcher for `python cookbook/99_docs/agent_os/multi_framework/support_tools.py` and exercised the in-process MCP HTTP app with temporary data in both environments.

**Result:** Initialized a session and discovered three tools. Reads returned the ticket and delivery estimate. Unknown IDs failed without creating the data directory. Two matching writes returned the same receipt. Conflicting text, an unknown ticket and blank inputs failed. Exactly one row remained in SQLite. No native harness, remote service or model calls.

### codex_support.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/99_docs/agent_os/multi_framework/codex_support.py` in both development and demo with temporary state and scripted SDK events. Used the in-process AgentOS API and intercepted the loopback server launcher.

**Result:** Import created no state. Startup prepared the workspace, a missing prompt returned 422, and two streamed requests reused the same read-only thread with escalation denied. Both runs could be read from SQLite after creating another app instance. Live provider behavior remains unverified.

## 25 December 2026 · Local service checks

### claude_support.py

**Status:** PASS (local HTTP registration)

**Result:** Both environments started the app under temporary storage, found `support-agent` over loopback and verified the workspace and SQLite file. No Claude process, inference, credentials or transcript behavior was tested.
