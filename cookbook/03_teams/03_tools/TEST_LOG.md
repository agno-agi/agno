# Test log

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### async_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/03_teams/03_tools/async_tools.py`. Delegate two support ticket lookups to an analyst and stream the team’s answer.

**Result:** The leader delegated to the analyst. Both async lookups reached the analyst before its answer returned to the leader.

---

### tool_hooks.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/03_teams/03_tools/tool_hooks.py`. Track both the stock check and the delegation that calls it.

**Result:** Both hooks printed elapsed time. Additional checks verified normal generator return, early close, a raised exception and a failed stream. Timing ran once in each case.

---

## 2026-12-24 · Async member tools

Offline checks in the development and demo environments used temporary directories and blocked network access. The script ran locally without credentials. Imports made no requests. Ruff, scoped mypy and the folder pattern check passed. The focused team tests passed in both environments (55 tests each). The commands below identify the entry points replayed offline.

### async_toolkit_context.py

**Status:** PASS (offline)

**Description:** Compare the member tools a team leader sees in synchronous and asynchronous runs.

```bash
python cookbook/03_teams/03_tools/async_toolkit_context.py
```

**Result:** The synchronous roster omitted both async-only tool names. The asynchronous roster included both. No provider key or model request was needed.

---

# Validation run 2026-02-15T00:43:27

### Pattern Check

**Status:** PASS

**Notes:** No pattern violations detected.

### OpenAIChat references

**Found in:**
- TEST_LOG.md

---

### async_tools.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/tools/agentql.py", line 8, in <module>
    import agentql
ModuleNotFoundError: No module named 'agentql'

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/03_tools/async_tools.py", line 14, in <module>
    from agno.tools.agentql import AgentQLTools
  File "/Users/ab/conductor/workspaces/agno/tallinn/libs/agno/agno/tools/agentql.py", line 11, in <module>
    raise ImportError("`agentql` not installed. Please install using `pip install agentql`")
ImportError: `agentql` not installed. Please install using `pip install agentql`

---

### custom_tools.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### member_information.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### member_tool_hooks.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### tool_call_limit.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### tool_choice.py

**Status:** PASS

**Description:** Example executed (demo run)

**Result:** PASS

---

### tool_hooks.py

**Status:** FAIL

**Description:** Example execution attempt

**Result:** FAIL. Timeout after 120s

---

