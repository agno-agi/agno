# mcp/tasks

Wait for a slow MCP tool that the server runs as a task (the `io.modelcontextprotocol/tasks` extension).

## Files

- `server.py`: a local MCP server with two task tools: `generate_report` (about 20 seconds) and `quarterly_report`, which first asks the user which quarter to cover.
- `agent.py`: an agent that calls `generate_report` with `enable_tasks=True`.
- `task_with_input.py`: an agent that calls `quarterly_report`; the task's question is answered on the console by `elicitation_handler`.
- `team_agent.py`: a team whose member calls `generate_report` as a task. Cancelling the team's run cancels the member's run, and the task on the server.
- `team_task_with_input.py`: a team whose member calls `quarterly_report`; the task's question is answered by `elicitation_handler`.
- `workflow_agent.py`: a workflow step's agent calls `generate_report` as a task. Cancelling the workflow's run cancels the task on the server.
- `workflow_task_with_input.py`: a workflow step's agent calls `quarterly_report`; the task's question is answered by `elicitation_handler`.

## How it works

```python
MCPTools(..., enable_tasks=True, task_timeout_seconds=120)
```

- The server answers the call with a task id, and `MCPTools` polls it until the result is ready.
- `task_timeout_seconds` (default 300) bounds the wait for a task. `timeout_seconds` still bounds ordinary requests.
- When the wait runs out, the Agno run is cancelled, or the call is cancelled, `MCPTools` sends `tasks/cancel` so the server stops the work too.
- If a task asks the user for input, the `elicitation_handler` answers it, and the answer is sent back to the task. `task_with_input.py` shows this. The time a person takes to answer counts towards `task_timeout_seconds`, not `timeout_seconds`.
- A task cannot call `ctx.elicit()` on the server. It returns `InputRequiredResult` and reads `ctx.input_responses` when it re-runs, as `quarterly_report` does.

Notes:

- Tasks exist only on the 2026-07-28 protocol, so `enable_tasks=True` uses `protocol_mode="auto"` for you. Passing `protocol_mode="legacy"` with it raises.
- Not supported with a caller-supplied `session`.
- Importing `fastmcp-tasks` makes every plain fastmcp `Client` in the process advertise tasks. `MCPTools` without `enable_tasks` is not affected.

## Run a report

Install the task extension and the OpenAI client. Use compatible FastMCP and FastMCP Tasks versions in the same environment. The examples were checked with both at 4.2.11. Set `OPENAI_API_KEY` for the model. These run local tools with sample data and can incur model charges.

```bash
uv pip install "agno[mcp-tasks]" openai
python cookbook/91_tools/mcp/tasks/agent.py
```

Each client starts its own copy of [server.py](server.py) over stdio. Keep it next to the client. The report takes about 20 seconds, longer than the 10-second limit on a single poll. Look for the sample 12% increase in demand and the customer segment behind it.

Use the following commands from the repository root to try the same tool as a team member or a workflow step.

```bash
python cookbook/91_tools/mcp/tasks/team_agent.py
python cookbook/91_tools/mcp/tasks/workflow_agent.py
```

## Answer a task in the terminal

Choose one client. When prompted, type `Q3` and wait about 15 seconds for the sales figures. Try pressing Enter at the prompt to decline. The tool should return without producing a report. The input handler answers the running task directly. For forms that pause a run until the user returns, see [elicitation](../elicitation/README.md).

```bash
python cookbook/91_tools/mcp/tasks/task_with_input.py
python cookbook/91_tools/mcp/tasks/team_task_with_input.py
python cookbook/91_tools/mcp/tasks/workflow_task_with_input.py
```
