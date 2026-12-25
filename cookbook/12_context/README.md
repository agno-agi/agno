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
| `GmailContextProvider` | Gmail | `query_gmail` and optional `update_gmail` |
| `GoogleCalendarContextProvider` | Google Calendar | `query_calendar` and optional `update_calendar` |
| `GoogleDriveContextProvider` | Google Drive via service account or OAuth | `query_<id>` (list / search / read sub-agent; all-drives aware) |
| `WikiContextProvider` + `FileSystemBackend` | A directory of markdown files | `query_<id>`, `update_<id>` (separate read/write sub-agents over `Workspace` tools) |
| `WikiContextProvider` + `GitBackend` | A clone of a git repo (PAT auth) | `query_<id>`, `update_<id>`; writes auto-commit, rebase, and push |
| `WikiContextProvider` + `NotionDatabaseBackend` | A Notion database (one row per page) mirrored as flat `.md` files; `notion_page_id` / `notion_last_edited` in frontmatter | `query_<id>`, `update_<id>`; writes round-trip through Notion blocks; conflict-detected on update |
| `WikiContextProvider` + `web=ContextBackend` | Wiki + web ingestion (e.g. `ExaMCPBackend`) | Write sub-agent gains web search/fetch so `update_<id>("add this paper")` fetches and digests in one hop |

Providers with write support accept `read=True, write=True` flags. Set `write=False` for a read-only surface (e.g. a code-managed voice wiki, an analytics-only DB), or `read=False` for a write-only sink. Both `False` raises.

## Cookbooks

| File | What it shows |
|------|---------------|
| [00_filesystem.py](00_filesystem.py) | Browse local files via `FilesystemContextProvider` |
| [01_web_exa.py](01_web_exa.py) | Web research via Exa's direct SDK (needs `EXA_API_KEY`) |
| [02_web_exa_mcp.py](02_web_exa_mcp.py) | Web research via Exa's keyless public MCP endpoint |
| [03_web_parallel.py](03_web_parallel.py) | Web research via Parallel's direct SDK |
| [04_database_read_write.py](04_database_read_write.py) | Write a contact and read it back with a separate read-only SQLite connection |
| [05_slack.py](05_slack.py) | Slack workspace: read channels (always) + optional post via `SLACK_WRITE_CHANNEL` |
| [06_mcp_server.py](06_mcp_server.py) | Wrap an MCP server; explicit `asetup` / `aclose` lifecycle |
| [06_slack_search_media.py](06_slack_search_media.py) | Search deployment messages and inspect screenshots with Gemini |
| [07_google_drive.py](07_google_drive.py) | Google Drive via a service account; reads a shared Doc |
| [08_multi_provider.py](08_multi_provider.py) | Combine a local upgrade guide, a release table and a public web search |
| [09_web_plus_slack.py](09_web_plus_slack.py) | Compositional: Slack topics feed per-topic web searches |
| [10_custom_provider.py](10_custom_provider.py) | Subclass `ContextProvider` for your own source |
| [11_web_parallel_mcp.py](11_web_parallel_mcp.py) | Web research via Parallel's public MCP endpoint (keyless; `PARALLEL_API_KEY` raises the ceiling) |
| [12_engineering_briefing.py](12_engineering_briefing.py) | Slack topics + codebase workspace + Parallel web into an engineering-sync briefing |
| [13_workspace.py](13_workspace.py) | Browse a repository root via `WorkspaceContextProvider` without virtualenv / scratch noise |
| [14_wiki_filesystem.py](14_wiki_filesystem.py) | Write a deployment runbook and look up its rollback step |
| [15_wiki_git.py](15_wiki_git.py) | Push a sample onboarding guide to a disposable repository with `--publish` |
| [15a_wiki_notion.py](15a_wiki_notion.py) | Create a call note in an empty Notion database with `--publish` |
| [16_wiki_with_web.py](16_wiki_with_web.py) | Fetch a Python proposal with Exa MCP, then answer from the local wiki |
| [17_wiki_dual.py](17_wiki_dual.py) | Use a writable product wiki and a read-only voice guide to draft a post |
| [18_gmail.py](18_gmail.py) | Summarize unread messages or save a draft |
| [19_calendar.py](19_calendar.py) | Find conflicts or schedule a planning event |
| [20_google_workspace.py](20_google_workspace.py) | Prepare a briefing from Calendar, Drive and Gmail |
| [21_gdrive_office.py](21_gdrive_office.py) | Summarize an Office file in Drive |
| [22_wiki_streaming_events.py](22_wiki_streaming_events.py) | Watch the parent and the wiki reader call tools |
| [23_wiki_agentos_streaming.py](23_wiki_agentos_streaming.py) | Serve a read-only wiki with AgentOS |
| [24_multi_context_streaming.py](24_multi_context_streaming.py) | Stream results from separate architecture and operations wikis |
| [25_write_tools_restriction.py](25_write_tools_restriction.py) | Append to a temporary SQLite audit log with a single write tool |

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

## More examples

Use `OPENAI_API_KEY` for the following examples, except for the Gemini demo. Use test data that you can share with the model and any external services. Run these commands from the Agno repository root.

### Files, FAQ and restricted writes

The filesystem and workspace readers inspect files in this checkout. The FAQ uses a dictionary. The audit log example gives the writer a single `record_event` function and prints the result from a temporary SQLite database. It needs SQLAlchemy and Python 3.11+ for the 30-second read timeout. Writes have no timeout.

```bash
.venvs/demo/bin/python cookbook/12_context/00_filesystem.py
.venvs/demo/bin/python cookbook/12_context/10_custom_provider.py
.venvs/demo/bin/python cookbook/12_context/13_workspace.py
.venvs/demo/bin/python cookbook/12_context/25_write_tools_restriction.py
```

### Publish a demo wiki

Both scripts print setup instructions unless you pass `--publish` and configure credentials. With that flag, writes affect the remote service. Only the temporary clone or mirror is removed on exit. Optionally set `WIKI_LOCAL_PATH` to an existing parent directory for temporary files.

- **Git** needs Git 2.31+, `WIKI_REPO_URL` and a `WIKI_GITHUB_TOKEN` with write access. Use a disposable HTTPS repository with an existing branch. The backend commits and pushes to `main` unless you set `WIKI_BRANCH`.
- **Notion** needs `notion-client`, `NOTION_API_KEY` and `NOTION_DATABASE_ID`. Share an empty test database with one data source with your integration. Give it read and write access. The example stops if it sees existing pages. Keep other writers out during the demo because a sync can replace blocks on every mirrored page.

```bash
.venvs/demo/bin/python cookbook/12_context/15_wiki_git.py --publish
.venvs/demo/bin/python cookbook/12_context/15a_wiki_notion.py --publish
```

### Search the web or use MCP

The SDK examples need `exa-py` and `EXA_API_KEY` or `parallel-web` and `PARALLEL_API_KEY`. The public MCP examples work without provider keys. The time server uses `uvx` and downloads the server on its first run.

```bash
.venvs/demo/bin/python cookbook/12_context/01_web_exa.py
.venvs/demo/bin/python cookbook/12_context/02_web_exa_mcp.py
.venvs/demo/bin/python cookbook/12_context/03_web_parallel.py
.venvs/demo/bin/python cookbook/12_context/06_mcp_server.py
.venvs/demo/bin/python cookbook/12_context/11_web_parallel_mcp.py
```

Use `agno[mcp]` and `openai`. Time queries use the server's tools directly. Change Tokyo to Rome and look for the local time. Web queries go through `query_web` and can make several paid OpenAI requests. Expect a release URL. The public search services also receive the query and can use your configured provider key.

### Read Slack and prepare a briefing

Set `SLACK_BOT_TOKEN` and invite the bot to a test channel. Set `SLACK_READ_CHANNEL` to its name (default `#agents`). Leave `SLACK_WRITE_CHANNEL` unset for read-only tools. Setting it enables real posting in 05 and 12. Give the bot access to the destination channel before testing writes.

The Gemini example needs `GOOGLE_API_KEY` and `google-genai`. Add `SLACK_USER_TOKEN` for message search and grant `files:read` to let the bot download screenshots. Both briefing examples use `PARALLEL_API_KEY`. Use sample Slack discussions suitable for external web queries.

```bash
.venvs/demo/bin/python cookbook/12_context/05_slack.py
.venvs/demo/bin/python cookbook/12_context/06_slack_search_media.py
.venvs/demo/bin/python cookbook/12_context/09_web_plus_slack.py
.venvs/demo/bin/python cookbook/12_context/12_engineering_briefing.py
```

### Read Google Workspace

Enable the APIs for the services you use and install `google-api-python-client`, `google-auth-httplib2` and `google-auth-oauthlib`. For browser OAuth, set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_PROJECT_ID`. Run from a private directory or protect the local token files. Alternatively set `GOOGLE_SERVICE_ACCOUNT_FILE`, share a test Drive folder with the service account and configure domain-wide delegation and `GOOGLE_DELEGATED_USER` for Gmail and the user's calendar.

All five examples start read-only. To save a real draft, add `--draft` to 18. To create an event, add `--schedule` to 19. Use a test account. Example 20 also supports `--task morning` and `--task follow-up`. For Office files, install `python-docx`, `openpyxl` and `python-pptx`.

```bash
.venvs/demo/bin/python cookbook/12_context/07_google_drive.py
.venvs/demo/bin/python cookbook/12_context/18_gmail.py
.venvs/demo/bin/python cookbook/12_context/19_calendar.py
.venvs/demo/bin/python cookbook/12_context/20_google_workspace.py
.venvs/demo/bin/python cookbook/12_context/21_gdrive_office.py
```
