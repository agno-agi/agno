# Connect an agent to MCP tools

Start with the [weather example](local_server/). The client starts a local Python server and asks for a forecast. Only the model uses an external service. Run from the repository root in a virtual environment with `OPENAI_API_KEY` set. Model calls can incur charges.

```bash
uv pip install "agno[mcp]" fastmcp openai
python cookbook/91_tools/mcp/local_server/client.py
```

Look for Friday rain in Lisbon and a temperature of 18 degrees Celsius. The weather comes from two sample tools. Try changing the city in the question.

## Compare tool names without a model

The [prefix example](tool_name_prefix.py) starts the same local weather server. Install `agno[mcp]` and `fastmcp`. No model or API key is needed.

```bash
python cookbook/91_tools/mcp/tool_name_prefix.py
```

The server lists `get_temperature` and `get_weather`. The agent sees `local_get_temperature` and `local_get_weather`. Change `tool_name_prefix` to distinguish these functions from another server’s weather tools.

## Choose a connection

| Example | How to run it |
| --- | --- |
| [Streamable HTTP](streamable_http_transport/) | Start the calendar server on port 8000. Run its client to ask two questions over one connection. |
| [Multiple servers](multiple_servers.py) | Leave the calendar server running and run `python cookbook/91_tools/mcp/multiple_servers.py`. The agent combines Friday’s outdoor workshop and a rainy forecast to suggest a backup plan. |
| [Legacy SSE](sse_transport/) | Use the calendar on port 8001 to try the older transport. |
| [Dynamic headers](dynamic_headers/) | Run the greeting server and AgentOS to see how two requests carry different user and tenant IDs. Stop the calendar server first to free port 8000. |
| [Agno documentation](agno_mcp.py) | Run `python cookbook/91_tools/mcp/agno_mcp.py` to ask the hosted documentation service how session IDs work. |

## Practice read-only tool selection

Run `uv pip install "agno[mcp]" fastmcp openai` and replace `openai` with the package in the table when needed. Set the listed model key for agent calls. For Node.js examples, use `npm install` with the listed packages in your working directory. The scripts use `npx` with offline package resolution. Run `python cookbook/91_tools/mcp/filesystem.py` from the repository root or substitute a filename below.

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

## Explore a database through MCP

Use only sample data that can be shared with the tool provider and model. Model calls and hosted services may incur charges.

### [Filter MCP Toolbox tools](mcp_toolbox_for_db.py)

Follow the [hotel demo setup](mcp_toolbox_demo/README.md) before running `python cookbook/91_tools/mcp/mcp_toolbox_for_db.py` from the repository root. By default the agent can search by hotel name or location. Compare the printed tools with `--single-tool` for a named location lookup or `--manual` to load that function after connecting. All three modes search for Basel hotels.

### [Inspect a Gibson schema](gibsonai.py)

Install `"agno[mcp]" openai` in your environment. Install the [Gibson CLI](https://docs.gibsonai.com/reference/cli-quickstart) separately. Make `gibson` available on your path. Sign in to a disposable project with read-only access and sample data. Run without arguments to list tool names and descriptions. No tool or model is invoked during discovery.

```bash
python cookbook/91_tools/mcp/gibsonai.py
```

Select a verified schema reader using `--schema-tool NAME` and set `OPENAI_API_KEY`. Use a supported name such as `get_schema` only if the server advertises it as a read operation. Confirm its permissions independently. If no suitable tool is available, stop after discovery. The agent suggests a relationship between posts and authors. It cannot create projects or deploy changes through the sample reader.

### [Search Qdrant with Gemini](qdrant.py)

Install `"agno[mcp]" google-genai` in your environment. Install the [Qdrant MCP server](https://github.com/qdrant/mcp-server-qdrant) separately and make `mcp-server-qdrant` available on your path. Set `QDRANT_URL`, a read-only `QDRANT_API_KEY` and `GEMINI_API_KEY`. Use an existing disposable collection with sample notes about dinosaurs and compatible vectors from `sentence-transformers/all-MiniLM-L6-v2`. The server may download embedding weights on first use.

```bash
python cookbook/91_tools/mcp/qdrant.py --collection YOUR_SAMPLE_COLLECTION
```

Replace the placeholder with your collection name. Check the cited notes or the explanation of missing evidence. Only `qdrant-find` is available to the agent. Keep ingestion separate from this search.

## Parse a PDF with Unstructured Transform

[unstructured_transform.py](unstructured_transform.py) sends a PDF to the hosted Transform service and uses Claude to request the processing steps. Choose a non-sensitive sample you can share with both providers. The providers may charge for requests. Install Node.js, set `ANTHROPIC_API_KEY` and set `TRANSFORM_SAMPLE_PDF` to the sample path. Authenticate in the browser on the first connection.

```bash
uv pip install -e "libs/agno[mcp]" anthropic httpx
npx -y mcp-remote https://mcp.transform.unstructured.io
python cookbook/91_tools/mcp/unstructured_transform.py
```

Stop the authentication command after it connects. The agent requests a signed upload URL, uploads the file, starts processing and polls for the result. Look for a download URL and keep it private.

## Other servers

For the four scripts with commands below, run `uv pip install "agno[mcp]" openai` and add `yfinance` for the profile comparison. Set `OPENAI_API_KEY` before making model calls. Use only data you can share with the provider and model. External calls may incur charges. The Node.js examples use offline package resolution through `npx`.

```bash
python cookbook/91_tools/mcp/sequential_thinking.py
python cookbook/91_tools/mcp/peer_cash.py
python cookbook/91_tools/mcp/getyoutubetranscript.py
python cookbook/91_tools/mcp/importly.py
```

### [Compare company profiles with Sequential Thinking](sequential_thinking.py)

Use the Sequential Thinking MCP server for a two-item checklist, then compare the sectors and industries returned by YFinanceTools. Install [Node.js](https://nodejs.org/en/download) and run `npm install @modelcontextprotocol/server-sequential-thinking` in your working directory. The [Sequential Thinking server](https://github.com/modelcontextprotocol/servers/tree/main/src/sequentialthinking) keeps a checklist of the fields and ticker symbols. Only `get_company_info` is enabled in YFinanceTools. Look for both NVDA and TSLA in the resulting table. Yahoo Finance can reject or rate-limit lookups.

### [Read the Peer Cash platform catalog](peer_cash.py)

Parse a read-only Peer Cash capabilities response into a structured list of platforms. Use Node.js 22 or newer. Run `npm install peer-cash-mcp@0.1.2` in your working directory. The agent sees only `peer_cash_capabilities` from the [Peer Cash server](https://github.com/zkp2p/peer-cash-mcp). Look for the platform names, network and asset in the resulting JSON. JSON mode lets the model use the server’s original tool schema. Keep wallet credentials and payment details out of this example. No order or transfer tools are registered.

### [Create one product image with Magic Hour](magic_hour.py)

Preview the request without an account. The default command prints the brief and stops, even if keys are set.

```bash
python cookbook/91_tools/mcp/magic_hour.py
```

1. Install `"agno[mcp]" openai` and set `MAGIC_HOUR_API_KEY`. Run the command again with `--list` to see the hosted tool names and descriptions. Choose an image creation tool and its matching `wait_for_` tool.
2. Set `OPENAI_API_KEY`. Add `--create-tool NAME` to the original command, replacing `NAME` with the creation tool. This can spend Magic Hour credits and incur model charges. Keep the returned project ID.
3. In a separate run, use `--wait-tool NAME --project-id ID` with the matching wait tool and project ID. This run gives the agent only the wait tool. It can take up to ten minutes per request. Model calls can incur charges.

If a request times out, check the existing project in Magic Hour before retrying. Another creation call can start a second billable project. The script prints the provider result directly. Treat signed download URLs as private and open them only after checking the destination.

### [Summarize a captioned talk](getyoutubetranscript.py)

Summarize three topics from captions and link to their start times. Set `GETYOUTUBETRANSCRIPT_API_KEY` for [GetYouTubeTranscript](https://getyoutubetranscript.com/developers). The default run prints help. To use service credits, pass `--video-id VIDEO_ID` with the 11-character ID of a talk you own and can share with both services. Check the caption language and timestamps. Only `get_youtube_transcript` is exposed.

### [Inspect an Importly metadata job](importly.py)

Read a video title and duration or check the status of an existing metadata job. Set `IMPORTLY_API_KEY` for [Importly](https://www.importly.io/docs/integrations/mcp). The default run lists operations without invoking a model or tool. Review the catalog before spending service credits. Pass `--video-id VIDEO_ID` for `get_basic_metadata` with the 11-character ID of a video you own. If the service returns a pending job, pass `--job-id JOB_ID --status-tool NAME` on a later run. Select only a reviewed read-only `check_` operation for that job. If the server has no matching operation, check the job through the provider. Each run exposes one selected tool to the model.

### Answer a tool’s questions

See [elicitation](elicitation/README.md) for console answers and AgentOS forms. Try [URL elicitation](url_elicitation/) to finish a step on a local page. A local server's `book_table` tool asks for a party size and time, and the `elicitation_handler` passed to `MCPTools` answers on the console, or declines.

### Run background tasks

See [tasks](tasks/README.md) to wait for a slow MCP tool in an agent, team or workflow. With `enable_tasks=True`, `MCPTools` polls the task for up to `task_timeout_seconds` and cancels it on the server if the wait runs out or the run is cancelled. `task_with_input.py` shows a task that stops to ask the user a question through `elicitation_handler`, then carries on. Requires `pip install 'agno[mcp-tasks]'` and `protocol_mode="auto"`.

## Local package setup

These examples call a locally installed Node.js package through `npx`. Install only the package required for the example in the directory where you will run the command. The scripts use offline package resolution. Their tools still contact external services. Use test data you can share with those services and the model.

- [Airbnb](airbnb.py) uses `npm install @openbnb/mcp-server-airbnb` and exposes only `airbnb_search`. Run `python cookbook/91_tools/mcp/airbnb.py`. The dates are printed with the results. Respect service restrictions and availability.
- [Stagehand](stagehand.py) uses the legacy Browserbase MCP interface. It requires an installed `@browserbasehq/mcp` package exposing `start`, `navigate`, `extract` and `end`. Set `BROWSERBASE_API_KEY`, `BROWSERBASE_PROJECT_ID`, `GEMINI_API_KEY` and `OPENAI_API_KEY`. Run `python cookbook/91_tools/mcp/stagehand.py`. The script opens a browser session and requests cleanup even if generation fails. Browser and model charges may apply. Check the [Browserbase setup](https://docs.browserbase.com/integrations/mcp/setup) for hosted deployments.

### [Inspect x402scan tools](x402scan_mcp_tools.py)

List the tools advertised by an installed x402scan MCP server. The default prints a startup notice. To inspect a trusted local installation of `@x402scan/mcp`, use Node.js and npm from that project and add `--connect`. Server startup may create a local wallet. Use a separate unfunded profile. Compare the count with the sorted function names. The script never calls a listed tool or hands payment access to a model.

```bash
uv pip install "agno[mcp]"
python cookbook/91_tools/mcp/x402scan_mcp_tools.py
```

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

## More information

- [MCP](https://modelcontextprotocol.io/introduction)
- [Agno MCP integration](https://docs.agno.com/tools/mcp/overview)
