# Context guide checks

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### refund_policy.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/context/refund_policy.py` from the repository root.

**Result:** The parent called query_docs. A second model request read the real temporary refunds.md and returned the 30-day deadline with the filename. The sample directory was removed.

---

### github_mcp.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/context/github_mcp.py` from the repository root.

**Result:** The simulated MCP server offered a read and a write tool. Only list_pull_requests reached the provider model. The parent received the summary. Missing token and failed connection stopped before the model call.

---

