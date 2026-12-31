# Context providers

Give an agent a way to ask a question about a source. Start with a local
[FAQ](00_quickstart/faq.py) and check the answer before adding a model.

Run from the Agno repository root with Agno installed. The commands below
use the demo environment from `./scripts/demo_setup.sh`.

```bash
.venvs/demo/bin/python cookbook/12_context/00_quickstart/faq.py
.venvs/demo/bin/python cookbook/12_context/00_quickstart/faq.py "What are your shipping times?"
```

The first question returns a 30-day return window. The second returns a
shipping estimate of 2–3 business days. Both run offline. To let an agent
ask the same provider, set `OPENAI_API_KEY` and add `--agent`. The agent
gets one tool called `query_faq`.

## Choose a source

| Section | What to try |
| --- | --- |
| [Quickstart](00_quickstart/) | Query the FAQ directly, give the tool to an agent and inspect the two source files. |
| [Local sources](01_local_sources/) | Explore a project, update a SQLite contact list or limit a writer to one function. |
| [Web and MCP](02_web_and_mcp/) | Compare SDK and MCP searches or expose a time server's tools directly. |
| [Slack](03_slack/) | Review a channel, inspect a screenshot or prepare an engineering briefing. |
| [Google Workspace](04_google_workspace/) | Read documents, prepare for a meeting or opt in to a draft or calendar event. |
| [Wikis](05_wikis/) | Write a local runbook and compare read-only, web, Git and Notion sources. |
| [Streaming](06_streaming/) | Follow tool calls from the parent agent to the wiki reader in Python and AgentOS. |

Model-backed examples send questions and retrieved content to the model
provider and can incur charges. Use test data you can share. Read the
section guide before enabling writes or connecting an account.

## How a provider works

- Call `query(question)` or `await aquery(question)` to get an `Answer`.
- Pass `provider.get_tools()` and `provider.instructions()` to an agent. Most providers expose `query_<id>`. A writable provider can also expose `update_<id>`.
- When a provider owns an asynchronous connection, call `asetup()` and `aclose()` in the same task. The [time server](02_web_and_mcp/time_server.py) uses `try` and `finally` to close the session on failure.

## Provider reference

| Provider | Source | Tools |
|----------|--------|-------|
| `FilesystemContextProvider` | Local directory tree | `query_<id>` (read-only `FileTools` sub-agent) |
| `WorkspaceContextProvider` | Local project workspace | `query_<id>` (read-only `Workspace` sub-agent with project-aware excludes) |
| `WebContextProvider` + `ExaMCPBackend` | Web via Exa's public MCP server (keyless / keyed) | `query_<id>` (search + fetch sub-agent) |
| `WebContextProvider` + `ExaBackend` | Web via Exa's direct SDK | `query_<id>` (search + fetch sub-agent) |
| `WebContextProvider` + `ParallelBackend` | Web via Parallel's direct SDK | `query_<id>` (search + fetch sub-agent) |
| `WebContextProvider` + `ParallelMCPBackend` | Web via Parallel's public MCP server (keyless / keyed) | `query_<id>` (search + fetch sub-agent) |
| `DatabaseContextProvider` | Any SQL database (SQLAlchemy) | `query_<id>`, `update_<id>` (separate read/write sub-agents) |
| `SlackContextProvider` | A Slack workspace | `query_<id>`, `update_<id>` (separate read/write sub-agents; writer only gets `send_message` + the lookup tools it needs) |
| `MCPContextProvider` | One MCP server | `query_<id>` (sub-agent over the server's tools) or flat tools in `mode=tools` |
| `GmailContextProvider` | Gmail | `query_gmail` and optional `update_gmail` |
| `GoogleCalendarContextProvider` | Google Calendar | `query_calendar` and optional `update_calendar` |
| `GoogleDriveContextProvider` | Google Drive via service account or OAuth | `query_<id>` (list / search / read sub-agent; all-drives aware) |
| `WikiContextProvider` + `FileSystemBackend` | A directory of markdown files | `query_<id>`, `update_<id>` (separate read/write sub-agents over `Workspace` tools) |
| `WikiContextProvider` + `GitBackend` | A clone of a git repo (PAT auth) | `query_<id>`, `update_<id>`; writes auto-commit, rebase, and push |
| `WikiContextProvider` + `NotionDatabaseBackend` | A Notion database (one row per page) mirrored as flat `.md` files; `notion_page_id` / `notion_last_edited` in frontmatter | `query_<id>`, `update_<id>`; writes round-trip through Notion blocks; conflict-detected on update |
| `WikiContextProvider` + `web=ContextBackend` | Wiki + web ingestion (e.g. `ExaMCPBackend`) | Write sub-agent gains web search/fetch so `update_<id>("add this paper")` fetches and digests in one hop |

For providers supporting both reads and writes, set `write=False` to expose only queries or `read=False` to expose only updates. Leave at least one enabled.
