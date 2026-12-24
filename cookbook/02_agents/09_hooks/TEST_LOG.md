# Test Log -- 09_hooks

## 2026-12-24 · Review a budget question before answering

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### pre_hook_input.py

**Status:** PASS (offline)

**Description:** Check a budget question with a second agent before answering it.

`python cookbook/02_agents/09_hooks/pre_hook_input.py`

**Result:** Four assessments produced one planning request and three rejected inputs. The hook also rejected an exception, a malformed result and an unsuccessful status.

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### post_hook_output.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates post hook output. Ran successfully and produced expected output.
**Result:** Completed successfully in 22s.

---

### pre_hook_input.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates pre hook input. Ran successfully and produced expected output.
**Result:** Completed successfully in 65s.

---

### session_state_hooks.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state hooks. Ran successfully and produced expected output.
**Result:** Completed successfully in 43s.

---

### stream_hook.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates stream hook. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### tool_hooks.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates tool hooks. Ran successfully and produced expected output.
**Result:** Completed successfully in 6s.

---

### session_state_hooks.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/02_agents/09_hooks/session_state_hooks.py` twice in development and demo with simulated model responses.

**Result:** Each question triggered one analysis and one answer. The second topic list contained both turns and no repeated topic. A fresh run started empty. No database file or live calls.

---
