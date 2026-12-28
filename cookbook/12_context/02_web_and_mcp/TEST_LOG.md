# Web search and MCP

## 28 December 2026

### [exa_search.py](exa_search.py), [exa_mcp.py](exa_mcp.py), [parallel_search.py](parallel_search.py), [parallel_mcp.py](parallel_mcp.py), [time_server.py](time_server.py), [release_research.py](release_research.py)

**Status:** PASS (offline)

**Description:** Inspect both SDK setups, simulate MCP sessions and combine three sources.

**Result:** Both SDK agents exposed query_web. Simulated search and time tools returned results and closed their sessions. The missing time server case stopped cleanly. The combined run retrieved the guide, Python 3.12 and a fixture URL. Forced errors also closed MCP. No uvx process or search SDK request ran.
