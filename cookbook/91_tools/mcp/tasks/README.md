# mcp/tasks

Wait for a slow MCP tool that the server runs as a task (the `io.modelcontextprotocol/tasks` extension).

## Files

- `server.py`: a local MCP server with two task tools: `generate_report` (about 20 seconds, reporting each step as it goes) and `quarterly_report`, which first asks the user which quarter to cover.
- `agent.py`: an agent that calls `generate_report` with `enable_tasks=True`.
- `agentos.py`: the same agent served by AgentOS, to follow the task's status in the run's stream.
- `parallel_calls.py`: one model response calls `generate_report` as a task alongside two async tools, one reporting its progress. Pass `openai`, `anthropic` or `gemini`.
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
- While the task runs, a streaming run sends a `ToolCallUpdated` event each time the task's status or status message changes (the message is the server's latest progress message). The task's status and message are the call's progress, in `tool.progress`, as any tool reports it (see [tool_progress.py](../../tool_progress.py)). The task itself is in `tool.mcp_task`: `task_id`, `status`, `status_message`, `poll_interval_ms`, `created_at` and `last_updated_at`. A poll that finds nothing new sends nothing.
- The tool call keeps the last status the server reported (`completed`, `failed` or `cancelled`) in `mcp_task`, in `ToolCallCompleted` and on the stored run. When the client stops waiting (the run is cancelled, or the task timeout runs out), `mcp_task` keeps the server's last status, such as `working`: the run's status (`RunCancelled`) or the tool call's error says what happened, since the server may not have confirmed the cancel.
- A task cannot call `ctx.elicit()` on the server. It returns `InputRequiredResult` and reads `ctx.input_responses` when it re-runs, as `quarterly_report` does.

Notes:

- Tasks exist only on the 2026-07-28 protocol, so `enable_tasks=True` uses `protocol_mode="auto"` for you. Passing `protocol_mode="legacy"` with it raises.
- Not supported with a caller-supplied `session`.
- `ToolCallUpdated` is streamed for an agent's run, a team member's included. A team's own toolkit keeps its task's final status on the tool call, but its stream does not send the updates yet.
- Importing `fastmcp-tasks` makes every plain fastmcp `Client` in the process advertise tasks. `MCPTools` without `enable_tasks` is not affected.

## Run

```bash
pip install 'agno[mcp-tasks]'
python cookbook/91_tools/mcp/tasks/agent.py
python cookbook/91_tools/mcp/tasks/agentos.py
python cookbook/91_tools/mcp/tasks/task_with_input.py
python cookbook/91_tools/mcp/tasks/team_agent.py
python cookbook/91_tools/mcp/tasks/team_task_with_input.py
python cookbook/91_tools/mcp/tasks/workflow_agent.py
python cookbook/91_tools/mcp/tasks/workflow_task_with_input.py
```

For `agentos.py`, connect `http://localhost:7777` at https://os.agno.com, open Report Agent, and ask "Generate a report on cloud storage demand and summarize it."

Requires `OPENAI_API_KEY`. The server is started by `agent.py`; do not run it separately.
