# Test Log

The development and demo environments used scripted model replies and real local MCP connections.

### client.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/local_server/client.py`. Request the forecast and temperature over stdio.

**Result:** Both runs received the expected tool results. A third run without a tool call stopped before printing an unsupported answer.

---

### server.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/local_server/server.py`. Serve the weather tools. The client normally starts this process.

**Result:** The client launched a Python subprocess and retrieved both weather values. The server received no model key.

---
