# Test Log

The development and demo environments used scripted model replies and real local MCP connections.

### client.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/streamable_http_transport/client.py`. Ask two questions on one calendar connection.

**Result:** Both runs received the expected tool results. A third run without a tool call stopped before printing an unsupported answer.

---

### server.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/streamable_http_transport/server.py`. Provide sample calendar data to the client.

**Result:** The Streamable HTTP endpoint returned Mira’s birthday and the workshop. Both tools ran over loopback on a temporary port.

---
