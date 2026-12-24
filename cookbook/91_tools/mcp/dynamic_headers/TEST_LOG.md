# Test Log: Dynamic MCP Headers

## 24 December 2026

The header checks ran in both environments. The loopback run used the development environment with scripted model responses.

### client.py

**Status:** PASS (offline)

**Description:** Forward run context to an MCP server. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/dynamic_headers/client.py` from the repository root.

**Result:** The header provider returned anonymous defaults at discovery and independent user, session, tenant and run IDs for two requests. A loopback FastMCP server and the AgentOS application returned separate greetings for Ada and Grace. Both requests returned HTTP 200 and the application closed its run sessions.

---

### server.py + client.py

**Status:** PASS (2026-07-24)

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Started the sibling FastMCP server on an unused test port,
constructed the AgentOS client app against it, and entered the application
lifespan. Queried `GET /health` and `GET /config`, then exercised
`header_provider` with a concrete `RunContext`.

**Result:** `/health` returned 200. `/config` returned 200 and listed
`dynamic-header-agent`. AgentOS connected `MCPTools` during startup, discovered
the `greet` tool, and closed the MCP session during shutdown. The provider
produced the expected user, session, run, tenant, and agent headers. The
recursive cookbook pattern checker inspected both Python files with zero
violations. No OpenAI model call was attempted, so the final MCP tool request
was not exercised with a live `OPENAI_API_KEY`.

---
