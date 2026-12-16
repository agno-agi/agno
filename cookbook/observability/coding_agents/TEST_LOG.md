# Coding agent tracing

Live runs on December 16, 2026 used copies of these scripts, local CLI sign-ins and fresh SQLite databases.

### codex_agent.py

**Status:** PASS

**Description:** Ran `cookbook/observability/coding_agents/codex_agent.py`. Codex inspected the example in read-only mode.

**Result:** The script printed the answer and two successful spans, Code Reviewer and shell.

---

### claude_agent.py

**Status:** PASS

**Description:** Ran `cookbook/observability/coding_agents/claude_agent.py`. Claude Code read its own example.

**Result:** The script printed the answer and two successful spans, Claude Code and Read.

---

### workflow.py

**Status:** PASS

**Description:** Ran `cookbook/observability/coding_agents/workflow.py` to review the workspace permissions.

**Result:** SQLite returned one tree with Review Changes, Review, Code Reviewer and shell in that order.

---

### agent_os.py

**Status:** PASS

**Description:** Served `cookbook/observability/coding_agents/agent_os.py` on an isolated localhost port. Called Claude Code and streamed a Codex run over HTTP.

**Result:** Both runs completed. The trace detail endpoint returned one agent and one tool per run with matching run IDs, durations and token totals.

---
