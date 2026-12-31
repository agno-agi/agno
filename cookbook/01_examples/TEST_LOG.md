# Application checks

## 27 December 2026

The three command-line examples ran twice with scripted model responses.
All four servers passed in-process health and configuration checks.
The wiki used only local backends. Live model calls, remote wiki writes and
MCP transport were outside this pass. See each project log for the checks.

## Earlier results

24 December 2026 · Agno 3.3.6

All four local AgentOS servers started twice and responded to HTTP requests.
MCP tool discovery passed for the three MCP servers. External connections
were blocked. Command-line examples ran twice with model responses intercepted.

- [Metrics Desk](metrics_desk/TEST_LOG.md)
- [Second Brain](second_brain/TEST_LOG.md)
- [Team Brain](team_brain/TEST_LOG.md)
- [Wiki](wiki/TEST_LOG.md)

The demo setup commands were checked for correct paths. Windows execution,
live model answers, optional remote wiki backends and the standalone pinned
dependency installation were not tested.
