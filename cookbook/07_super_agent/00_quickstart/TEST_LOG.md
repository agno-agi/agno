# 07_super_agent/00_quickstart checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### discovery.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/00_quickstart/discovery.py` from the repository root.

**Result:** Daily Brief appeared with its manifest description. The agent’s own description stayed empty.

---

### diagnostics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/00_quickstart/diagnostics.py` from the repository root.

**Result:** The database check passed. The key check failed when absent and passed with a placeholder, which never appeared in the output.

---

### goals.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/00_quickstart/goals.py` from the repository root.

**Result:** A scripted manager called create_company_goal through the chat endpoint. The Goal appeared at /company/goals and survived a new app instance using the same SQLite database.

---
