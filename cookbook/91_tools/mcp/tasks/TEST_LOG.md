# Test Log

## 31 December 2026 · Offline checks

### agentos.py, parallel_calls.py, server.py

**Status:** PASS

**Description:** Built the Report Agent app with the server launch intercepted. Ran the inventory and report tools with simulated delays and progress recorders.

**Result:** The app targeted localhost. Inventory emitted three updates and the report emitted four before returning the 12% change in demand. No model was called.

---

### parallel_calls.py (openai, anthropic, gemini)

**Status:** PASS

**Description:** One streamed run per provider: `OpenAIResponses` (`gpt-5.6-luna`), `Claude` (`claude-sonnet-5-5`) and `Gemini` (`gemini-3.7-flash`). The agent has `generate_report` from `server.py` (`enable_tasks=True`), `check_inventory` (reports its progress three times with `report_tool_progress`) and `get_exchange_rate` (reports nothing). Asked to call all three at once. Run on 2026-12-29.

**Result:** On all three providers the first model response made all three tool calls, which ran at the same time. The task's updates ("Collecting data", "Analyzing demand", "Writing the report", "Checking figures", then `completed`) interleaved with `check_inventory`'s three progress updates, each naming its own call. Every update came before its call's `ToolCallCompleted`. All three completions came once the 20-second task finished, as on main, where a batch's completions follow its slowest call. The run's tool calls kept the last progress: `completed` for the task, "Checking the south warehouse" with `{"step": 3, "of": 3}` for `check_inventory`, none for `get_exchange_rate`. Each run completed with a summary of the three results. No errors.

---

### agentos.py

**Status:** PASS

**Description:** The Report Agent (`gpt-5.6-luna`) served by AgentOS on port 7777, its `generate_report` tool on `server.py` running as a task (`enable_tasks=True`). `server.py`'s `generate_report` now reports each step's progress. One streamed run over REST (`POST /agents/report-agent/runs`, `stream=true`), then the stored run read back. Run on 2026-12-18.

**Result:** Between `ToolCallStarted` (3s) and `ToolCallCompleted` (23s) the stream sent `ToolCallUpdated` events as the task changed: `working`, then "Collecting data", "Analyzing demand", "Writing the report" and "Checking figures" about 5 seconds apart, then `completed`, each carrying the task id, `poll_interval_ms` 5000 and the task's timestamps. `ToolCallCompleted` and the stored run kept `mcp_task` with status `completed`. Before this change the stream had nothing between `ToolCallStarted` and `ToolCallCompleted`. No server errors.

---

## 28 December 2026 · Background reports and the [quarter prompt](_quarter.py)

**PASS** Ran 35 offline cases in each interpreter with simulated model output and in-memory FastMCP servers. All six [report clients](README.md) completed with the original 15- or 20-second task durations. Other cases covered an invalid quarter followed by Q3, decline, skipped or failed calls, timeout and cancellation of the parent run. Demo Python used a temporary import path for the matching FastMCP and FastMCP Tasks 4.2.11 packages. No live provider calls.

### agent.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) calls `generate_report` on the local `server.py`, which runs it as a task taking about 20 seconds. `MCPTools` uses `protocol_mode="auto"`, `enable_tasks=True`, `timeout_seconds=10` and `task_timeout_seconds=120`. Run with fastmcp 4.2.6 and fastmcp-tasks 4.2.6.

**Result:** The call outlived the 10 second request timeout and returned the report; the agent summarized it (response in 29.3s). Also checked against `@modelcontextprotocol/server-everything`: `trigger-elicitation-request-async`, a task that asks for user input, returns the answer for accept, decline and cancel through `elicitation_handler`, and `trigger-long-running-operation` completes.

---

### task_with_input.py

**Status:** PASS

**Description:** Agent (`gpt-5.6-luna`) calls `quarterly_report` on the local `server.py` with `enable_tasks=True` and a console `elicitation_handler`. The task first returns `InputRequiredResult` asking which quarter to cover, then takes about 15 seconds. Run in a pseudo-terminal with answers typed after a pause. fastmcp 4.2.6 and fastmcp-tasks 4.2.6.

**Result:** Debug log shows `MCP tool 'quarterly_report' is running as task ...` before the question. Answering `Q3` returned the Q3 report and the agent summarized it (29s). An invalid answer (`third`) printed "Please choose one of Q1, Q2, Q3, Q4." and asked again; `Q2` then returned the Q2 report. An empty answer declined, the task returned "No report was generated", and the agent said the quarter selection was declined. `agent.py` still calls `generate_report` after the new tool was added to `server.py`.

---

### agent.py + task_with_input.py (no protocol_mode)

**Status:** PASS

**Description:** Both cookbooks re-run on 2026-12-10 with `protocol_mode="auto"` removed: `enable_tasks=True` now selects it.

**Result:** `agent.py` returned the cloud market report through `generate_report`. `task_with_input.py` asked "Which quarter should the sales report cover?", and `Q2` returned the Q2 summary.

---

### team_agent.py

**Status:** PASS

**Description:** A team (`gpt-5.6-luna`) delegates to a Report Analyst member whose `generate_report` tool runs as a task (`enable_tasks=True`, `timeout_seconds=10`, `task_timeout_seconds=120`), then summarizes it. Run on 2026-12-15.

**Result:** The debug log shows "MCP tool 'generate_report' is running as task ..."; the call outlived the 10-second request timeout, and the server's "demand is up 12% quarter over quarter, led by enterprise customers" reached the team's streamed summary. About 1 minute end to end.

---

### team_task_with_input.py

**Status:** PASS

**Description:** A team (`gpt-5.6-luna`) delegates to a Sales Analyst member whose `quarterly_report` task asks which quarter to cover; `elicitation_handler` answers on the console. Answer `Q2` piped on stdin. Run on 2026-12-15.

**Result:** "The task asks: Which quarter should the sales report cover?"; with `Q2` the team returned the Q2 report: revenue $4.2M, up 8% quarter over quarter, top region EMEA.

---

### workflow_agent.py

**Status:** PASS

**Description:** A workflow whose step's Report Analyst (`gpt-5.6-luna`) calls `generate_report` as a task (`enable_tasks=True`, `timeout_seconds=10`, `task_timeout_seconds=120`). Run on 2026-12-15 with `AGNO_DEBUG=true`.

**Result:** The debug log shows "MCP tool 'generate_report' is running as task"; the call outlived the 10-second request timeout and the server's "demand is up 12% quarter over quarter, led by enterprise customers" reached the streamed summary.

---

### workflow_task_with_input.py

**Status:** PASS

**Description:** A workflow whose step's Sales Analyst calls `quarterly_report` as a task; the task asks which quarter, and `elicitation_handler` answers. Answer `Q2` piped on stdin. Run on 2026-12-15.

**Result:** "The task asks: Which quarter should the sales report cover?"; with `Q2` the workflow returned the Q2 summary: revenue $4.2M, up 8% quarter over quarter, top region EMEA.

---

## Background tasks, 25 December 2026

Checked in the development and demo interpreters with isolated temporary state, scripted model responses and the real local server over an in-memory FastMCP transport. All imports and missing-key paths passed. No network access, subprocess startup or live model calls. Both runs used FastMCP and FastMCP Tasks 4.2.11, supplied to demo from a temporary dependency directory. Separate direct tool probes observed server cancellation on timeout and on caller cancellation.

### agent.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/tasks/agent.py` through an agent with task polling.

**Result:** The 20-second report completed across multiple polls with a 10-second request limit. Skipped calls and tool errors stopped the example.

---

### task_with_input.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/tasks/task_with_input.py` through an agent with task polling.

**Result:** The handler retried invalid input, accepted Q3 and resumed through tasks/update for the full 15-second report. Declining returned no report. Skipped calls and tool errors stopped the example.

---

### team_agent.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/tasks/team_agent.py` through a delegated team member with task polling.

**Result:** The 20-second report completed across multiple polls with a 10-second request limit. Skipped calls and tool errors stopped the example.

---

### team_task_with_input.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/tasks/team_task_with_input.py` through a delegated team member with task polling.

**Result:** The handler retried invalid input, accepted Q3 and resumed through tasks/update for the full 15-second report. Declining returned no report. Skipped calls and tool errors stopped the example.

---

### workflow_agent.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/tasks/workflow_agent.py` through a workflow step with task polling.

**Result:** The 20-second report completed across multiple polls with a 10-second request limit. Skipped calls and tool errors stopped the example.

---

### workflow_task_with_input.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/tasks/workflow_task_with_input.py` through a workflow step with task polling.

**Result:** The handler retried invalid input, accepted Q3 and resumed through tasks/update for the full 15-second report. Declining returned no report. Skipped calls and tool errors stopped the example.

---
