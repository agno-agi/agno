# Test Log

## Database clients, 25 December 2026

Both development and demo interpreters passed import and missing-key checks. These offline runs used in-memory FastMCP, scripted model responses, synthetic toolbox-core manifests and a temporary SQLite translation of the sample SQL. Network and subprocess access were blocked. Neither environment included the real toolbox-core SDK. No live provider, database, container or package command was run.

### agent.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/mcp_toolbox_demo/agent.py` with fixtures. Use a filtered MCP Toolbox agent to explore the sample hotels interactively.

**Result:** The terminal loop handled an initial tier search, a second search by name and exit. It excluded a write operation added to the manifest and closed both connections on discovery failure.

---

### agent_os.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/mcp_toolbox_demo/agent_os.py` with fixtures. Expose two Toolbox searches through a local AgentOS app.

**Result:** An in-process ASGI request reached the two-tool agent and reported a Basel hotel. The app excluded writes even with an extra booking entry in the fixture manifest. Verified loopback startup arguments and shutdown.

---

### hotel_management_typesafe.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/mcp_toolbox_demo/hotel_management_typesafe.py` with fixtures. Constrain a hotel search by location and tier, then parse a typed list of matches.

**Result:** The schema accepted the typed Zurich input and parsed a boutique hotel. Skipped or failed lookups and unavailable manifests stopped the example.

---

### hotel_management_workflows.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/mcp_toolbox_demo/hotel_management_workflows.py` with fixtures. Connect a database search to a workflow preview and require explicit confirmation for a sample update.

**Result:** Preview and decline exposed no write operation. An explicit match and exact confirmation changed only ID 4 in the synthetic table. Repeating it returned no changed row. Mismatched IDs, empty or malformed results, EOF, manifest and tool failures were covered. Failed searches stopped before the model.

---
