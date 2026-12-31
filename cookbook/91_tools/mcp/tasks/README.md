# Wait for a background report

Install Agno with the MCP task extension and set `OPENAI_API_KEY`. Run the commands from the repository root in the same Python environment. The reports use fictional data. Model calls can incur charges.

```bash
uv pip install "agno[mcp-tasks]" openai
python cookbook/91_tools/mcp/tasks/agent.py
```

The [agent](agent.py) starts [a local report server](server.py) over standard I/O. The tool takes about 20 seconds. Look for a 12% rise in demand and the customer segment behind it.

## Choose a report

| Run the task with | Generate a demand report | Ask which quarter to cover |
| --- | --- | --- |
| An agent | [agent.py](agent.py) | [task_with_input.py](task_with_input.py) |
| A team member | [team_agent.py](team_agent.py) | [team_task_with_input.py](team_task_with_input.py) |
| A workflow step | [workflow_agent.py](workflow_agent.py) | [workflow_task_with_input.py](workflow_task_with_input.py) |

To try a different runner, substitute its filename in the command above. Each example starts and closes its own server.

```bash
python cookbook/91_tools/mcp/tasks/task_with_input.py
```

Type `Q3` when prompted. After about 15 seconds, look for $4.2 million in revenue and an 8% increase. Try another run and press Enter to decline. The task should end without producing a report.

The [quarter prompt](_quarter.py) answers the task through `elicitation_handler`. The server returns `InputRequiredResult` and reads the answer from `ctx.input_responses` when the task runs again. For a form that pauses an Agno run until the user returns, see [elicitation](../elicitation/).

## Follow task progress

[Parallel calls](parallel_calls.py) requests a report, inventory and an exchange rate in one turn. Run one command with the corresponding provider package and key. Look for updates from the report and inventory tools before each finishes. The sample exchange rate has no intermediate updates.

```bash
python cookbook/91_tools/mcp/tasks/parallel_calls.py openai
python cookbook/91_tools/mcp/tasks/parallel_calls.py anthropic
python cookbook/91_tools/mcp/tasks/parallel_calls.py gemini
```

[Report Agent](agentos.py) serves the report tool through AgentOS. Connect `http://127.0.0.1:7777` in [Agno OS](https://os.agno.com) and ask “Generate a report on cloud storage demand and summarize it.” Watch for the report steps, then stop the server with Ctrl+C.

```bash
uv pip install -e "libs/agno[mcp-tasks,os,sqlite]" openai
python cookbook/91_tools/mcp/tasks/agentos.py
```

- While the task runs, a streaming run sends a `ToolCallUpdated` event each time the task's status or status message changes (the message is the server's latest progress message). The task's status and message are the call's progress, in `tool.progress`, as any tool reports it (see [tool_progress.py](../../building_tools/tool_progress.py)). The task itself is in `tool.mcp_task`: `task_id`, `status`, `status_message`, `poll_interval_ms`, `created_at` and `last_updated_at`. A poll that finds nothing new sends nothing.
- The tool call keeps the last status the server reported (`completed`, `failed` or `cancelled`) in `mcp_task`, in `ToolCallCompleted` and on the stored run. When the client stops waiting (the run is cancelled, or the task timeout runs out), `mcp_task` keeps the server's last status, such as `working`: the run's status (`RunCancelled`) or the tool call's error says what happened, since the server may not have confirmed the cancel.
- `ToolCallUpdated` is streamed for an agent's run, a team member's included. A team's own toolkit keeps its task's final status on the tool call, but its stream does not send the updates yet.

## How the timeouts work

With `enable_tasks=True`, the server returns a task ID. Agno polls for the result. The first example allows 10 seconds per request and 120 seconds for the whole task. The quarterly examples allow 300 seconds, including time spent answering the prompt. When a task times out or its run is cancelled, Agno sends `tasks/cancel` to the server.

## Protocol and package versions

- Tasks require the 2026-07-28 protocol. Enabling tasks selects `protocol_mode="auto"`. A legacy connection or a caller-supplied session cannot run these examples.
- Use compatible versions of FastMCP and FastMCP Tasks. These examples were checked with both at 4.2.11.
- Importing `fastmcp_tasks` makes plain FastMCP clients in that process advertise tasks. For Agno's `MCPTools`, set `enable_tasks=True` explicitly.
