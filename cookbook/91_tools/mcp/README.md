# Connect an agent to MCP tools

Start with the [weather example](local_server/). The client starts a local Python server and asks for a forecast. Only the model uses an external service. Run from the repository root in a virtual environment with `OPENAI_API_KEY` set. Model calls can incur charges.

```bash
uv pip install "agno[mcp]" fastmcp openai
python cookbook/91_tools/mcp/local_server/client.py
```

Look for Friday rain in Lisbon and a temperature of 18 degrees Celsius. The weather comes from two sample tools. Try changing the city in the question.

## Choose a connection

| Example | How to run it |
| --- | --- |
| [Streamable HTTP](streamable_http_transport/) | Start the calendar server on port 8000. Run its client to ask two questions over one connection. |
| [Multiple servers](multiple_servers.py) | Leave the calendar server running and run `python cookbook/91_tools/mcp/multiple_servers.py`. The agent combines Friday’s outdoor workshop and a rainy forecast to suggest a backup plan. |
| [Legacy SSE](sse_transport/) | Use the calendar on port 8001 to try the older transport. |
| [Dynamic headers](dynamic_headers/) | Run the greeting server and AgentOS to see how two requests carry different user and tenant IDs. Stop the calendar server first to free port 8000. |
| [Agno documentation](agno_mcp.py) | Run `python cookbook/91_tools/mcp/agno_mcp.py` to ask the hosted documentation service how session IDs work. |

## Practice read-only tool selection

Install `uv pip install "agno[mcp]" fastmcp openai` and replace `openai` with the package in the table when needed. Set the listed model key for agent calls. For Node.js examples, use `npm install` with the listed packages in your working directory. The scripts use `npx` with offline package resolution. Run `python cookbook/91_tools/mcp/filesystem.py` from the repository root or substitute a filename below.

Choose trusted servers, test data and read-only permissions. Verify the available operations before running an agent. Tools can contact external services and return content to the model. Service and model charges may apply.

| Example | Model package and key | Setup and what to check |
| --- | --- | --- |
| [bgpt.py](bgpt.py) | `anthropic` · `ANTHROPIC_API_KEY` | Set `BGPT_API_KEY` if required by your plan. Compare the evidence and publication details in the response. |
| [brave.py](brave.py) | `anthropic` · `ANTHROPIC_API_KEY` | Use a local installation of `@modelcontextprotocol/server-brave-search` with `BRAVE_API_KEY`. The example exposes only `brave_web_search`. |
| [cli.py](cli.py) | `openai` · `OPENAI_API_KEY` | Set `GITHUB_TOKEN` to a read-only token for public repositories. After the first answer, try `Read LICENSE in agno-agi/agno` or type `exit`. Requests use GitHub’s hosted read-only endpoint. |
| [emem.py](emem.py) | `openai` · `OPENAI_API_KEY` | Inspect the emem catalog before selecting a public historical lookup. Verify dates, coverage and sources before relying on the result. The default run lists names and descriptions without a model call. Review the tool and permissions, then pass `--read-tool NAME` to expose just that operation. Only select a trusted read-only tool. |
| [filesystem.py](filesystem.py) | `openai` · `OPENAI_API_KEY` | Install `@modelcontextprotocol/server-filesystem` locally. The filesystem server gets a new directory containing only a sample README. Look for the project purpose and license. The model receives temporary paths and sample text. |
| [groq_mcp.py](groq_mcp.py) | `groq` · `GROQ_API_KEY` | Install `@modelcontextprotocol/server-filesystem` locally. The caller owns the client context. Pass the connected session to `MCPTools` and initialize it before the agent runs. The caller closes the client at the end. The model receives temporary paths and sample text. |
| [include_exclude_tools.py](include_exclude_tools.py) | `openai` · `OPENAI_API_KEY` | Install `@openbnb/mcp-server-airbnb` and `@modelcontextprotocol/server-google-maps` locally. Set `GOOGLE_MAPS_API_KEY`. The printed registry should show one search from each server. `maps_place_details` is explicitly excluded. |
| [include_tools.py](include_tools.py) | `groq` · `GROQ_API_KEY` | Install `@modelcontextprotocol/server-filesystem` locally. Inspect the printed names before Groq reads a sample license. Try removing a tool and observe which lookup is missing. The model receives temporary paths and sample text. |
| [notion_mcp_agent.py](notion_mcp_agent.py) | `openai` · `OPENAI_API_KEY` | Install `@notionhq/notion-mcp-server` locally. Set `NOTION_TOKEN` for a read-only integration shared only with test pages. Enter a page title, then `exit`. This client requires the `API-post-search` tool. |
| [oxylabs.py](oxylabs.py) | `google-genai` · `GEMINI_API_KEY` | Install `oxylabs-mcp` on your PATH and set `OXYLABS_USERNAME` and `OXYLABS_PASSWORD` for a test account. Choose a page-reading operation. Scraping requests can incur charges. The default run lists names and descriptions without a model call. Review the tool and permissions, then pass `--read-tool NAME` to expose just that operation. Only select a trusted read-only tool. |
| [parallel.py](parallel.py) | `anthropic` · `ANTHROPIC_API_KEY` | Set `PARALLEL_API_KEY` for authenticated requests if available. Compare the search result with `--fetch`, which asks Claude to retrieve the Agno overview. Only one operation is exposed per run. |
| [protocol_mode.py](protocol_mode.py) | `openai` · `OPENAI_API_KEY` | Compare the default `legacy` mode with `--mode auto`. Both list tools without calling a model. Liveness can be true without a ping on sessionless connections. Add `--tool NAME` for a reviewed documentation search operation. |
| [structured_content.py](structured_content.py) | `anthropic` · `ANTHROPIC_API_KEY` | Look for the structured payload before Claude’s answer. The hook also handles a text-only response and returns the original tool result. |

## Other servers

### GitHub Agent (`github.py`)

[List up to three open issues](github.py) with the hosted GitHub MCP server.

### Multiple MCP Servers (`multiple_servers.py`)

The agent uses two local servers with different transports.

### Sequential Thinking (`sequential_thinking.py`)

This example shows how to use the MCP agent to perform sequential thinking.

### Airbnb Agent (`airbnb.py`)

[Search Barcelona](airbnb.py) for two adults on a future weekend. See the local package setup below.

### Peer Cash Agent (`peer_cash.py`)

This example connects to the published Peer Cash MCP server to discover fiat payout rails, read market-rate estimates, prepare unsigned Base USDC cash-outs, and track their order state. Wallet custody stays outside the agent: the server never accepts private keys, signs transactions, or broadcasts them.

### Protocol Mode (`protocol_mode.py`)

This example shows how to choose which MCP protocol era `MCPTools` negotiates. The default `"legacy"` keeps the session-based era, where the connection is long-lived and `is_alive()` pings it. `"auto"` negotiates the newest era both sides support; the 2026-07-28 era is sessionless, so requests are self-contained and there is no connection to keep alive. Keep `"legacy"` for a server that gates access on initialize, holds per-session state, or pushes `elicitation/create` during an open call. Elicitation through `InputRequiredResult` works on `"auto"`.

### Magic Hour Agent (`magic_hour.py`)

This example connects to Magic Hour's hosted MCP server to create images and videos. It shows bearer authentication, long-running render handling, reuse of project IDs after timeouts, and exact output URL retrieval.

### GetYouTubeTranscript Agent (`getyoutubetranscript.py`)

This example connects to GetYouTubeTranscript's hosted MCP server to read and research YouTube videos: transcripts in any caption language a video has, YouTube search, and channel and playlist data. It shows bearer authentication and quoting with timestamps.

### Importly Agent (`importly.py`)

This example connects to Importly's hosted MCP server to turn any video or audio link - YouTube, TikTok, X, podcasts and 1000+ other sites - into a downloadable file, a timestamped transcript, or full metadata. It shows bearer authentication, async jobs the agent polls, and paging through a playlist, channel or podcast feed.

### Elicitation (`elicitation/`)

This example shows how to answer an MCP server's request for user input mid tool call. A local server's `book_table` tool asks for a party size and time, and the `elicitation_handler` passed to `MCPTools` answers on the console, or declines.

### Tasks (`tasks/`)

This example shows how to wait for a slow MCP tool that the server runs as a task. With `enable_tasks=True`, `MCPTools` polls the task for up to `task_timeout_seconds` and cancels it on the server if the wait runs out or the run is cancelled. `task_with_input.py` shows a task that stops to ask the user a question through `elicitation_handler`, then carries on. Requires `pip install 'agno[mcp-tasks]'` and `protocol_mode="auto"`.

## Local package setup

These examples call a locally installed Node.js package through `npx`. Install only the package required for the example in the directory where you will run the command. The scripts use offline package resolution. Their tools still contact external services. Use test data you can share with those services and the model.

- [Airbnb](airbnb.py) uses `npm install @openbnb/mcp-server-airbnb` and exposes only `airbnb_search`. Run `python cookbook/91_tools/mcp/airbnb.py`. The dates are printed with the results. Respect service restrictions and availability.
- [Stagehand](stagehand.py) uses the legacy Browserbase MCP interface. It requires an installed `@browserbasehq/mcp` package exposing `start`, `navigate`, `extract` and `end`. Set `BROWSERBASE_API_KEY`, `BROWSERBASE_PROJECT_ID`, `GEMINI_API_KEY` and `OPENAI_API_KEY`. Run `python cookbook/91_tools/mcp/stagehand.py`. The script opens a browser session and requests cleanup even if generation fails. Browser and model charges may apply. Check the [Browserbase setup](https://docs.browserbase.com/integrations/mcp/setup) for hosted deployments.
- [Peer Cash](peer_cash.py) requires Node.js 22 or newer and `npx`.

## Try one lookup

Use the repository root and install `"agno[mcp]" openai`. Set `OPENAI_API_KEY` for the agent examples. Choose a test account with sample data you can share. Retrieved records go to the model. Calls can incur charges.

| Script | Setup | Result |
| --- | --- | --- |
| [stripe.py](stripe.py) | Set `STRIPE_API_KEY` to a restricted test key with product read access. Use a test catalog containing only sample products. | Only `list_products` is exposed. Look for up to three names and IDs or an empty catalog. |
| [github.py](github.py) | Set `GITHUB_TOKEN` to a read-only token that can list public issues. See the [GitHub MCP server](https://github.com/github/github-mcp-server) for setup. | The only available tool is `list_issues`. Check the issue numbers against the Agno repository. Try a different public repository. |
| [supabase.py](supabase.py) | Set `SUPABASE_PROJECT_REF` and a project-scoped `SUPABASE_ACCESS_TOKEN` for a disposable development project. See [Supabase MCP](https://supabase.com/docs/guides/getting-started/mcp) for setup. | The server receives a project reference, a read-only flag and the database feature group. The agent can call only `list_tables`. Compare the response with the public schema. Table metadata goes to the model. |
| [graphiti.py](graphiti.py) | Run a local [Graphiti MCP server](https://github.com/getzep/graphiti/tree/main/mcp_server) at `http://127.0.0.1:8000/mcp/` with a sample entry in the `cookbook` group. | The agent searches facts in the example group and reports what the diary says about a recent project. Try a topic absent from the diary. The search leaves the diary unchanged. |
| [mem0.py](mem0.py) | Install the [Mem0 MCP server](https://github.com/mem0ai/mem0-mcp) on your command path. Set `MEM0_API_KEY` for a test account with sample code review preferences for user `cookbook`. | The agent searches existing preferences for user `cookbook` before reviewing a small Python function. Check whether the suggestion cites an actual preference. It cannot add new memories through this toolkit. |

For example, run `.venvs/demo/bin/python cookbook/91_tools/mcp/github.py`. Substitute the selected filename to try another lookup.

### Pipedream Connect

Use a Pipedream Connect development project with a connected sample account. Set `MCP_ACCESS_TOKEN`, `PIPEDREAM_PROJECT_ID` and `PIPEDREAM_EXTERNAL_USER_ID` for that user. See [Pipedream Connect](https://pipedream.com/docs/connect/mcp/developers/) for credentials. The examples use the development environment. The [discovery script](pipedream_auth.py) makes no model call.

1. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/pipedream_auth.py slack`. Substitute the app slug below if needed.
2. Review the tool names and descriptions. Set `MCP_READ_TOOL` to the exact name of the read-only tool for the selected task. This choice controls what the model can call. Use an account with read-only permissions and repeat discovery when changing apps.
3. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/pipedream_slack.py` or substitute the matching script.

| App slug | Task |
| --- | --- |
| `slack` | [List public channel names](pipedream_slack.py) |
| `google_calendar` | [List the next three events](pipedream_google_calendar.py) |
| `linkedin` | [Read the connected profile](pipedream_linkedin.py) |

See [dynamic headers](dynamic_headers/README.md) to try a local MCP server with two different users.

## Other examples

From this directory, run

```bash
python github.py
python peer_cash.py
python magic_hour.py
python getyoutubetranscript.py
```

## More information

- [MCP](https://modelcontextprotocol.io/introduction)
- [Agno MCP integration](https://docs.agno.com/tools/mcp/overview)
