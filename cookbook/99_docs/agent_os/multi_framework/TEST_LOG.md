# Multi-framework guide test log

### codex_support.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/99_docs/agent_os/multi_framework/codex_support.py` in both development and demo with temporary state and scripted SDK events. Used the in-process AgentOS API and intercepted the loopback server launcher.

**Result:** Import created no state. Startup prepared the workspace, a missing prompt returned 422, and two streamed requests reused the same read-only thread with escalation denied. Both runs could be read from SQLite after creating another app instance. Live provider behavior remains unverified.
