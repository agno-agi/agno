# 06_coding_agents/00_quickstart checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### claude_basic.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/06_coding_agents/00_quickstart/claude_basic.py` from the repository root.

**Result:** The Claude adapter completed the threshold question with a scripted SDK response and no tools.

---

### codex_basic.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/06_coding_agents/00_quickstart/codex_basic.py` from the repository root.

**Result:** The read-only Codex adapter printed the scripted free shipping answer.

---

### claude_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/06_coding_agents/00_quickstart/claude_tools.py` from the repository root.

**Result:** The completed run recorded reads of the policy and the boundary order. A response with no tool evidence exited with the expected error.

---

### codex_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/06_coding_agents/00_quickstart/codex_tools.py` from the repository root.

**Result:** Exercised successful, failed and missing shell results. Only a successful read passed the evidence check.

---
