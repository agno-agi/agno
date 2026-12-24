# Context Providers

`agno.context` exposes a uniform API for plugging an external source
into an agent as a natural-language tool.

A `ContextProvider` owns two things:

1. `query(question)` / `aquery(question)` — natural-language access; returns an `Answer`.
2. `get_tools()` — the tool surface the calling agent sees. By default,
   this is a single `query_<id>` tool (plus `update_<id>` for writable
   providers) that routes through a scoped sub-agent.

Providers that hold async resources (MCP sessions, watched inboxes,
etc.) also implement `asetup()` / `aclose()`. Callers should bracket
their use with these so the resource's lifetime is owned by a single
task — typically wired into the application lifespan.

Providers ship in this package:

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
| `GoogleDriveContextProvider` | Google Drive via service account | `query_<id>` (list / search / read sub-agent; all-drives aware) |
| `WikiContextProvider` + `FileSystemBackend` | A directory of markdown files | `query_<id>`, `update_<id>` (separate read/write sub-agents over `Workspace` tools) |
| `WikiContextProvider` + `GitBackend` | A clone of a git repo (PAT auth) | `query_<id>`, `update_<id>`; writes auto-commit, rebase, and push |
| `WikiContextProvider` + `NotionDatabaseBackend` | A Notion database (one row per page) mirrored as flat `.md` files; `notion_page_id` / `notion_last_edited` in frontmatter | `query_<id>`, `update_<id>`; writes round-trip through Notion blocks; conflict-detected on update |
| `WikiContextProvider` + `web=ContextBackend` | Wiki + web ingestion (e.g. `ExaMCPBackend`) | Write sub-agent gains web search/fetch so `update_<id>("add this paper")` fetches and digests in one hop |

All read+write providers (`WikiContextProvider`, `DatabaseContextProvider`, `SlackContextProvider`) accept `read=True, write=True` flags. Set `write=False` for a read-only surface (e.g. a code-managed voice wiki, an analytics-only DB), or `read=False` for a write-only sink. Both `False` raises.

## Cookbooks

| File | What it shows |
|------|---------------|
| `00_filesystem.py` | Browse local files via `FilesystemContextProvider` |
| `01_web_exa.py` | Web research via Exa's direct SDK (needs `EXA_API_KEY`) |
| `02_web_exa_mcp.py` | Web research via Exa's keyless public MCP endpoint |
| `03_web_parallel.py` | Web research via Parallel's direct SDK |
| [04_database_read_write.py](04_database_read_write.py) | Write a contact and read it back with a separate read-only SQLite connection |
| `05_slack.py` | Slack workspace: read channels (always) + optional post via `SLACK_WRITE_CHANNEL` |
| `06_mcp_server.py` | Wrap an MCP server; explicit `asetup` / `aclose` lifecycle |
| `07_google_drive.py` | Google Drive via a service account; reads a shared Doc |
| [08_multi_provider.py](08_multi_provider.py) | Combine a local upgrade guide, a release table and a public web search |
| `09_web_plus_slack.py` | Compositional: Slack topics feed per-topic web searches |
| `10_custom_provider.py` | Subclass `ContextProvider` for your own source |
| `11_web_parallel_mcp.py` | Web research via Parallel's public MCP endpoint (keyless; `PARALLEL_API_KEY` raises the ceiling) |
| `12_engineering_briefing.py` | Slack topics + codebase workspace + Parallel web into an engineering-sync briefing |
| `13_workspace.py` | Browse a repository root via `WorkspaceContextProvider` without virtualenv / scratch noise |
| [14_wiki_filesystem.py](14_wiki_filesystem.py) | Write a deployment runbook and look up its rollback step |
| `15_wiki_git.py` | Same provider against a real git remote; auto-commits and pushes (env-gated on `WIKI_REPO_URL` / `WIKI_GITHUB_TOKEN`) |
| `15a_wiki_notion.py` | Same provider against a Notion database (flat: one row per page); files a customer call summary and prints the local mirror path + Notion page URL (env-gated on `NOTION_API_KEY` / `NOTION_DATABASE_ID`) |
| [16_wiki_with_web.py](16_wiki_with_web.py) | Fetch a Python proposal with Exa MCP, then answer from the local wiki |
| [17_wiki_dual.py](17_wiki_dual.py) | Use a writable product wiki and a read-only voice guide to draft a post |
| [22_wiki_streaming_events.py](22_wiki_streaming_events.py) | Watch the parent and the wiki reader call tools |
| [23_wiki_agentos_streaming.py](23_wiki_agentos_streaming.py) | Serve a read-only wiki with AgentOS |
| [24_multi_context_streaming.py](24_multi_context_streaming.py) | Stream results from separate architecture and operations wikis |

## Try the local examples

Use the demo environment from `./scripts/demo_setup.sh` and set `OPENAI_API_KEY`. The parent agent and each provider agent make paid model calls. The SQLite and filesystem examples below create fresh data for each run and remove their temporary directories on exit. The SQLite examples require SQLAlchemy.

```bash
.venvs/demo/bin/python cookbook/12_context/04_database_read_write.py
.venvs/demo/bin/python cookbook/12_context/14_wiki_filesystem.py
.venvs/demo/bin/python cookbook/12_context/17_wiki_dual.py
.venvs/demo/bin/python cookbook/12_context/22_wiki_streaming_events.py
```

Look for Ada and Grace in the contacts table. In the wiki examples, check the printed runbook for the rollback step and the list of tools for `query_company_voice`. The voice guide has no update tool. In the streaming example, change `stream_sub_agent_events` to `False` to hide the reader's tool calls.

The next two examples also use the public Exa MCP service, with an optional `EXA_API_KEY`. Install `agno[mcp]` if needed. The multi-provider agent should find the sample app version and its Python requirement before searching the public docs. The wiki writer fetches PEP 602 and saves a summary. The reader only sees the saved page.

```bash
.venvs/demo/bin/python cookbook/12_context/08_multi_provider.py
.venvs/demo/bin/python cookbook/12_context/16_wiki_with_web.py
```

## Stream wiki searches through AgentOS

Install `agno[os]` if needed and set `OPENAI_API_KEY`. Start one server at a time. Each server has a private, temporary wiki and read-only query tools. Open [the configuration endpoint](http://127.0.0.1:7777/config) to confirm the agent ID. Requests to the run endpoint make paid OpenAI calls.

```bash
.venvs/demo/bin/python cookbook/12_context/23_wiki_agentos_streaming.py
```

From a second terminal, watch for `query_wiki` and the reader's `read_file` events.

```bash
curl -N http://127.0.0.1:7777/agents/wiki-assistant/runs \
  -F 'message=How do we deploy our service? Cite the wiki page.' \
  -F stream=true -F stream_events=true
```

Stop the server with Ctrl+C, then try two wikis.

```bash
.venvs/demo/bin/python cookbook/12_context/24_multi_context_streaming.py
```

In the second terminal, ask a question that needs both `query_arch` and `query_ops`.

```bash
curl -N http://127.0.0.1:7777/agents/platform-assistant/runs \
  -F 'message=Which database backs the user service and what should I check if it slows down?' \
  -F stream=true -F stream_events=true
```

Stop the server with Ctrl+C to release its temporary directory.

## Other examples

The Git and Notion examples write to external services. Use a disposable repository or database and a dedicated local mirror.

```bash
# Local sources with OpenAI model calls
OPENAI_API_KEY=... .venvs/demo/bin/python cookbook/12_context/00_filesystem.py
OPENAI_API_KEY=... .venvs/demo/bin/python cookbook/12_context/10_custom_provider.py
OPENAI_API_KEY=... .venvs/demo/bin/python cookbook/12_context/13_workspace.py

# Wiki against a real git repo (PAT auth; pushes commits)
OPENAI_API_KEY=... \
    WIKI_REPO_URL=https://github.com/<owner>/<repo>.git \
    WIKI_GITHUB_TOKEN=ghp_... \
    .venvs/demo/bin/python cookbook/12_context/15_wiki_git.py

# Wiki against a Notion database (integration token + database id)
OPENAI_API_KEY=... \
    NOTION_API_KEY=ntn_... \
    NOTION_DATABASE_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx \
    .venvs/demo/bin/python cookbook/12_context/15a_wiki_notion.py

# Exa SDK (keyed) — higher throughput
OPENAI_API_KEY=... EXA_API_KEY=... .venvs/demo/bin/python cookbook/12_context/01_web_exa.py

# Keyless Exa MCP — no signup required
OPENAI_API_KEY=... .venvs/demo/bin/python cookbook/12_context/02_web_exa_mcp.py

# Keyless Parallel MCP — no signup required; set PARALLEL_API_KEY for higher limits
OPENAI_API_KEY=... .venvs/demo/bin/python cookbook/12_context/11_web_parallel_mcp.py

# Parallel SDK
OPENAI_API_KEY=... PARALLEL_API_KEY=... .venvs/demo/bin/python cookbook/12_context/03_web_parallel.py

# Slack bot token (xoxb-...); set SLACK_WRITE_CHANNEL=#channel to also demo posting
OPENAI_API_KEY=... SLACK_BOT_TOKEN=xoxb-... .venvs/demo/bin/python cookbook/12_context/05_slack.py

# `uvx` on PATH (ships with `uv`) — the MCP time server is downloaded on first run
OPENAI_API_KEY=... .venvs/demo/bin/python cookbook/12_context/06_mcp_server.py

# Google service-account JSON with at least one folder shared to its email
OPENAI_API_KEY=... GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/sa.json \
    .venvs/demo/bin/python cookbook/12_context/07_google_drive.py

# Compositional demo (Slack topics -> per-topic Parallel web searches)
OPENAI_API_KEY=... PARALLEL_API_KEY=... SLACK_BOT_TOKEN=xoxb-... \
    .venvs/demo/bin/python cookbook/12_context/09_web_plus_slack.py

# Advanced briefing demo (Slack topics -> codebase workspace -> Parallel web)
OPENAI_API_KEY=... PARALLEL_API_KEY=... SLACK_BOT_TOKEN=xoxb-... \
    .venvs/demo/bin/python cookbook/12_context/12_engineering_briefing.py
```
