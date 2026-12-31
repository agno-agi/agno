# Test log

## 28 December 2026 · Start with the local roster

**PASS** Checked the two rosters in async_toolkit_context.py without a model request. The async tools appeared in the async roster. Replayed async_tools.py and tool_hooks.py in both environments with scripted responses.

## 28 December 2026 · Choose members for each run

**PASS** [callable_members.py](callable_members.py) ran in both environments with scripted replies. The first request exposed the writer. The second added the researcher. The script moved unchanged and both earlier paths resolve to it. Live delegation was not tested.

## 27 December 2026 · Offline replay

**PASS** · All 9 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### async_toolkit_context.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/02_tools/async_toolkit_context.py` from the repository root.

**Result:** Both async tool names appeared in the local roster without credentials or model requests.

---

## 25 December 2026 · Team guide checks

Development and demo interpreters imported each listed script in a fresh process without credentials, stdout or working-directory changes. Offline runs used isolated data and scripted replies with network access blocked. Live service behavior, model decisions and token usage remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [custom_tools.py](custom_tools.py) | PASS (offline) | France hit the FAQ. Japan triggered a second delegation path with a simulated search result. |
| [member_information.py](member_information.py) | PASS (offline) | The leader called the roster tool. The next model request contained both member descriptions. |
| [member_tool_hooks.py](member_tool_hooks.py) | PASS (offline) | The editor changed only its schedule. The viewer kept the monthly schedule after a denied delegation. Direct viewer, unknown and anonymous writes also raised permission errors. |
| [message_history_in_tool_hooks.py](message_history_in_tool_hooks.py) | PASS (offline) | The pre-hook and wrapper saw the member's message history. A single tool response supplied the fixed Tokyo forecast. |
| [tool_call_limit.py](tool_call_limit.py) | PASS (offline) | One price lookup succeeded. When the fixture requested shipping too, the framework reported that the lookup was skipped. |
| [tool_choice.py](tool_choice.py) | PASS (offline) | Checked the flat function choice. The script returned Europe/London after one request without another model turn. |

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### async_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/03_teams/02_tools/async_tools.py`. Delegate two support ticket lookups to an analyst and stream the team’s answer.

**Result:** The leader delegated to the analyst. Both async lookups reached the analyst before its answer returned to the leader.

---

### tool_hooks.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/03_teams/02_tools/tool_hooks.py`. Track both the stock check and the delegation that calls it.

**Result:** Both hooks printed elapsed time. Additional checks verified normal generator return, early close, a raised exception and a failed stream. Timing ran once in each case.

---

## 2026-12-24 · Async member tools

Offline checks in the development and demo environments used temporary directories and blocked network access. The script ran locally without credentials. Imports made no requests. Ruff, scoped mypy and the folder pattern check passed. The focused team tests passed in both environments (55 tests each). The commands below identify the entry points replayed offline.

### async_toolkit_context.py

**Status:** PASS (offline)

**Description:** Compare the member tools a team leader sees in synchronous and asynchronous runs.

```bash
python cookbook/03_teams/02_tools/async_toolkit_context.py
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
  File "/Users/ab/conductor/workspaces/agno/tallinn/cookbook/03_teams/02_tools/async_tools.py", line 14, in <module>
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
