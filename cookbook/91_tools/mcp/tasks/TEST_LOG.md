# Test Log

### parallel_calls.py (openai, anthropic, gemini)

**Status:** PASS

**Description:** One streamed run per provider: `OpenAIResponses` (`gpt-5.6-luna`), `Claude` (`claude-sonnet-5-5`) and `Gemini` (`gemini-3.7-flash`). The agent has `generate_report` from `server.py` (`enable_tasks=True`), `check_inventory` (reports its progress three times with `report_tool_progress`) and `get_exchange_rate` (reports nothing). Asked to call all three at once. Run on 2026-12-29.

**Result:** On all three providers the first model response made all three tool calls, which ran at the same time. The task's updates ("Collecting data", "Analyzing demand", "Writing the report", "Checking figures", then `completed`) interleaved with `check_inventory`'s three progress updates, each naming its own call. Every update came before its call's `ToolCallCompleted`. All three completions came once the 20-second task finished, as on main, where a batch's completions follow its slowest call. The run's tool calls kept the last progress: `completed` for the task, "Checking the south warehouse" with `{"step": 3, "of": 3}` for `check_inventory`, none for `get_exchange_rate`. Each run completed with a summary of the three results. No errors.

---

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

### agentos.py

**Status:** PASS

**Description:** The Report Agent (`gpt-5.6-luna`) served by AgentOS on port 7777, its `generate_report` tool on `server.py` running as a task (`enable_tasks=True`). `server.py`'s `generate_report` now reports each step's progress. One streamed run over REST (`POST /agents/report-agent/runs`, `stream=true`), then the stored run read back. Run on 2026-12-18.

**Result:** Between `ToolCallStarted` (3s) and `ToolCallCompleted` (23s) the stream sent `ToolCallUpdated` events as the task changed: `working`, then "Collecting data", "Analyzing demand", "Writing the report" and "Checking figures" about 5 seconds apart, then `completed`, each carrying the task id, `poll_interval_ms` 5000 and the task's timestamps. `ToolCallCompleted` and the stored run kept `mcp_task` with status `completed`. Before this change the stream had nothing between `ToolCallStarted` and `ToolCallCompleted`. No server errors.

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
