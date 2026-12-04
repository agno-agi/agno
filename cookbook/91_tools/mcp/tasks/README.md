# mcp/tasks

Wait for a slow MCP tool that the server runs as a task (the `io.modelcontextprotocol/tasks` extension).

## Files

- `server.py`: a local MCP server whose `generate_report` tool runs as a task and takes about 20 seconds.
- `agent.py`: an agent that calls it with `enable_tasks=True`.

## How it works

```python
MCPTools(..., protocol_mode="auto", enable_tasks=True, task_timeout_seconds=120)
```

- The server answers the call with a task id, and `MCPTools` polls it until the result is ready.
- `task_timeout_seconds` (default 300) bounds the wait for a task. `timeout_seconds` still bounds ordinary requests.
- When the wait runs out, the Agno run is cancelled, or the call is cancelled, `MCPTools` sends `tasks/cancel` so the server stops the work too.
- If a task asks the user for input, the `elicitation_handler` answers it (see `../elicitation/`).

Notes:

- Tasks exist only on the 2026-07-28 protocol, so `protocol_mode="auto"` is required.
- Not supported with a caller-supplied `session`.
- Importing `fastmcp-tasks` makes every plain fastmcp `Client` in the process advertise tasks. `MCPTools` without `enable_tasks` is not affected.

## Run

```bash
pip install 'agno[mcp-tasks]'
python cookbook/91_tools/mcp/tasks/agent.py
```

Requires `OPENAI_API_KEY`. The server is started by `agent.py`; do not run it separately.
