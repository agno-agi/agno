# Dynamic MCP Headers

This pair shows how an MCP client can derive request headers from Agno's
`RunContext`. The AgentOS app owns the `MCPTools` connection lifecycle, so the
tool client connects during application startup and closes cleanly during
shutdown.

## Files

| File | Description |
|---|---|
| `server.py` | Local FastMCP server that logs the identity headers it receives. |
| `client.py` | AgentOS app whose MCPTools header provider forwards run, user, session, tenant, and agent identity. |

## Prerequisites

- `OPENAI_API_KEY` for the model-backed run
- The demo environment or a virtual environment with `"agno[mcp]" fastmcp openai fastapi uvicorn` installed. Use the repository root in all three terminals.

## Run

Start the MCP server:

```bash
python cookbook/91_tools/mcp/dynamic_headers/server.py
```

In another terminal, start AgentOS:

```bash
python cookbook/91_tools/mcp/dynamic_headers/client.py
```

Then create a run:

```bash
curl -fsS http://127.0.0.1:7777/agents/dynamic-header-agent/runs \
  -F 'message=Use the greet tool to greet Ada.' \
  -F 'user_id=ada' \
  -F 'session_id=ada-demo' \
  -F 'metadata={"tenant_id":"shop-ada"}' \
  -F 'stream=false'
```

The MCP server log shows the forwarded user and agent identity. The server should show `ada` and `shop-ada`. Without a tenant in run metadata, the example uses `no-tenant`. Repeat with `user_id=grace`, tenant `shop-grace` and a new session ID. Check that each greeting uses the matching identity. These sample headers do not authenticate a user. Use test identities, then stop both processes with Ctrl+C.
