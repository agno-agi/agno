# Test Log

## 31 December 2026 · Offline checks

### unstructured_transform.py

**Status:** PASS

**Description:** Passed a temporary PDF fixture to upload_file with a simulated HTTP client.

**Result:** The client received the fixture bytes and the tool returned HTTP 200. No file was sent to a service.

---

## 28 December 2026 · Service previews and discovery

**PASS** [Magic Hour](magic_hour.py) passed 13 offline cases in development and demo Python. An in-memory FastMCP server and scripted model replies checked tool selection, missing credentials, service failure, skipped calls, a pending project and a signed URL. Preview with keys opened no connection. The creation and wait runs each exposed only the selected tool and returned its original text. There was no media generation or download.

[x402scan](x402scan_mcp_tools.py) printed the startup warning without starting a server. A simulated session checked local package resolution, sorted discovery and cleanup. No wallet was created and no listed function was called.

## 28 December 2026 · [tool_name_prefix.py](tool_name_prefix.py)

**PASS** Ran the bundled weather server over standard I/O in development and demo Python with credentials unset. The two server names were unchanged. Agno registered both with the local_ prefix. No model calls were made.

## 2026-12-25 · MCP tool names

Checked in both development and demo Python. Each script imported in a fresh process without credentials. Runs used isolated temporary state and simulated model responses with outbound access blocked.

### tool_name_prefix.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/mcp/tool_name_prefix.py` — List MCP tools with a development prefix.

**Result:** An in-memory session returned a tool named `search`. Agno exposed `dev_search` to the simulated model and closed the session. No connection to the documentation service was attempted.

---

## Local transports and simulated integrations

Both Python environments used simulated model replies. Remote tools and external packages were replaced with in-memory FastMCP fixtures. No live credentials, browsers or hosted services were used. Provider availability remains unverified.

### multiple_servers.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/multiple_servers.py`. Plan a workshop with two local servers.

**Result:** A real loopback calendar and stdio weather subprocess each supplied their own result to the agent. Both environments completed two runs and rejected a reply without tool calls.

---

### agno_mcp.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/agno_mcp.py`. Ask how to reuse a conversation.

**Result:** The documentation lookup reached the agent. A failed tool result stopped the script.

---

### airbnb.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/airbnb.py`. Look up a weekend stay with a local package.

**Result:** The stdio configuration selected the installed package without a robots override. Only airbnb_search was exposed. No npm command ran.

---

### github.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/github.py`. List issues on the read-only endpoint.

**Result:** The connection used the read-only path. Only list_issues was exposed.

---

### stripe.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/stripe.py`. List products in a test catalog.

**Result:** A restricted test key went into the authorization header. Live, missing and unrestricted key fixtures stopped before connection. Only list_products was exposed.

---

### stagehand.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/stagehand.py`. Ask the legacy browser service for a digest.

**Result:** The simulated session closed after two normal runs, a skipped tool call, a model error and an extraction failure. Only navigate and extract were exposed to the agent. No real browser launched.

---

### supabase.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/supabase.py`. Inspect a sample project.

**Result:** The URL kept read-only mode and the project scope. Only list_tables was exposed.

---

### pipedream_auth.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/pipedream_auth.py`. Discover tools for connected sample apps.

**Result:** Three app slugs selected the matching development headers. Discovery made no model or tool calls.

---

### pipedream_slack.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/pipedream_slack.py`. Use a single selected lookup for the connected Slack account.

**Result:** The app and external user matched. Two lookups succeeded and a failed lookup stopped the script.

---

### pipedream_google_calendar.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/pipedream_google_calendar.py`. Use a single selected lookup for the connected Google Calendar account.

**Result:** The app and external user matched. Two lookups succeeded and a failed lookup stopped the script.

---

### pipedream_linkedin.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/91_tools/mcp/pipedream_linkedin.py`. Use a single selected lookup for the connected LinkedIn account.

**Result:** The app and external user matched. Two lookups succeeded and a failed lookup stopped the script.

---

## 24 December 2026

Both environments used an in-memory FastMCP service and scripted responses. The tests checked the connection settings, tool selection and shutdown. Each agent succeeded twice and handled a failed lookup. The Mem0 executable was simulated. No external service or live model ran.

### github.py

**Status:** PASS (offline)

**Description:** List open issues with GitHub MCP. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/github.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### supabase.py

**Status:** PASS (offline)

**Description:** Inspect sample tables with Supabase MCP. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/supabase.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### graphiti.py

**Status:** PASS (offline)

**Description:** Search a diary with Graphiti MCP. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/graphiti.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### mem0.py

**Status:** PASS (offline)

**Description:** Review a function with Mem0 preferences. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/mem0.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### pipedream_auth.py

**Status:** PASS (offline)

**Description:** Discover Pipedream tools for one connected app. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/pipedream_auth.py` from the repository root.

**Result:** All three app selections printed the available names without a tool invocation or model request.

---

### pipedream_google_calendar.py

**Status:** PASS (offline)

**Description:** List calendar events with Pipedream. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/pipedream_google_calendar.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### pipedream_slack.py

**Status:** PASS (offline)

**Description:** List Slack channels with Pipedream. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/pipedream_slack.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### pipedream_linkedin.py

**Status:** PASS (offline)

**Description:** Read a LinkedIn profile with Pipedream. Run `.venvs/demo/bin/python cookbook/91_tools/mcp/pipedream_linkedin.py` from the repository root.

**Result:** Only the selected lookup reached the model. The in-memory MCP service returned a sample record, which reached the final answer. Missing credentials and failed tool calls stopped the script.

---

### getyoutubetranscript.py

**Status:** NOT RUN

**Description:** Connects to GetYouTubeTranscript's production Streamable HTTP MCP endpoint through Agno's `MCPTools` with bearer authentication and runs a research task with OpenAI.

**Result:** Not run end to end through Agno. Checked directly against the endpoint: `initialize` and `tools/list` succeed and list 13 tools (`get_youtube_transcript`, `search_youtube`, channel and playlist tools, `get_credits`); a `tools/call` with an invalid bearer token returns HTTP 401, and one without a token returns `invalid_token`. The example passes Python compilation; Ruff was not run.

---

### magic_hour.py

**Status:** PASS

**Description:** Connects to Magic Hour's production Streamable HTTP MCP endpoint through Agno's `MCPTools` with bearer authentication and discovers the available media-generation and project workflow tools. The check uses an invalid test token so it cannot create a billable project.

**Result:** MCP initialization completed, Agno discovered 44 tools, and `ping` returned `pong`. The authenticated `account_retrieve` tool rejected the invalid token with HTTP 401, so the check could not create a billable project. The example also passes Python compilation, Ruff formatting, and Ruff lint checks. A paid end-to-end generation remains intentionally untested until a reviewer credential is provided securely.

---

### peer_cash.py

**Status:** PASS

**Description:** Uses Agno 2.9.0 `MCPTools` to launch `peer-cash-mcp@0.1.2` over stdio with the same command as the cookbook, completes MCP initialization, and calls the live production capabilities tool.

**Result:** Agno discovered all nine tools and `peer_cash_capabilities` returned the Base 8453 USDC destination plus the live payout catalog. A regression check also parsed all nine MCP tools with the cookbook's structured output enabled and confirmed that `peer_cash_prepare` is no longer marked strict, avoiding OpenAI's incompatible strict-schema rewrite. The example passes Python compilation and Ruff checks.

---

### structured_content.py

**Status:** PASS

**Description:** Connects to the hosted DeepWiki MCP server (public, no auth) and asks
about facebook/react. Verifies the agent answers from the tool's `structuredContent`
and that `structured_content_hook` reads the typed object from
`ToolResult.metadata["structured_content"]`.

**Result:** `ask_question` returned successfully (with `timeout_seconds=60` for DeepWiki's
slower analysis), the hook printed the `structured_content` payload read from metadata, and
the agent produced a grounded one-sentence answer about the repository.

---

### unstructured_transform.py

**Status:** PASS

**Description:** End-to-end run against the hosted Unstructured Transform MCP server (`https://mcp.transform.unstructured.io`) via `mcp-remote`. Sample input: 1-page PDF at `$TMPDIR/sample.pdf` (1923 bytes). Agent orchestrated the full five-step flow autonomously: `request_file_upload_url` -> `upload_file` (local `@tool` PUT via `httpx`) -> `transform_files` with `chunk_by_title` -> polling `check_transform_status` until COMPLETED -> `get_transform_results` with `output_format=json`.

**Result:** COMPLETED. Agent response time 73.9s (dominated by server-side partition + chunk; balance is model tool-call orchestration). Returned 2 elements (`CompositeElement` + `Table`, TATR extraction) totaling 1216 characters. `upload_file` invoked exactly once, on the source PDF, returning `HTTP 200`. Signed download URL for the Element JSON returned for out-of-band GET (agent reported the URL to the user rather than calling `upload_file` on it, per the tool docstring).

### Pending

**Status:** NOT RUN

**Description:** Tests for the other cookbook files in this directory have not been executed yet in this workspace.

**Result:** Add individual run results after executing examples.

---

### mem0.py, supabase.py

**Status:** PASS (model only)

**Description:** Moved off `o4-mini`, which OpenAI shut down on 2026-10-23, to `OpenAIResponses(id="gpt-5.6-terra")`. `OpenAIChat` rejects function tools for this model (`use /v1/responses or set reasoning_effort to 'none'`), so both examples switch to `OpenAIResponses`.

**Result:** An async run with a function tool and `ReasoningTools` completes on `OpenAIResponses(id="gpt-5.6-terra")` and errors on `OpenAIChat`.

---

### graphiti.py

**Status:** PASS

**Description:** Moved off `o3-mini` to `OpenAIResponses(id="gpt-5.6-sol")`. Ran against the Graphiti MCP server (`zepai/knowledge-graph-mcp`) on SSE at `localhost:8000/sse`.

**Result:** The agent calls `add_memory`, `get_episodes`, `search_nodes` and `search_memory_facts` and answers.

---

## Read-only MCP clients, 25 December 2026

Both development and demo interpreters ran the scripts with a temporary home directory, in-memory FastMCP servers and scripted model replies. Imports used no credentials. Network access and subprocess creation were blocked. These checks exclude live model responses, remote tool names, authentication, package startup and protocol negotiation.

### bgpt.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/bgpt.py` with fixtures. Find three papers and compare the strength of their evidence.

**Result:** Only search_papers reached Claude. Checked anonymous and authenticated connections.

---

### brave.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/brave.py` with fixtures. Ask Claude to find the official Tokyo weather forecast using Brave Search.

**Result:** Inspected the offline package arguments and Brave key handoff. Only web search was available.

---

### cli.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/cli.py` with fixtures. Start a read-only GitHub session and inspect a repository README.

**Result:** An initial question and a terminal follow-up both used get_file_contents. Verified the read-only URL and bearer header.

---

### emem.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/emem.py` with fixtures. Discover emem tools and choose a place lookup for a historical question.

**Result:** Discovery used no model or tool invocation. The selected lookup reached the agent alone. An absent tool was rejected.

---

### filesystem.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/filesystem.py` with fixtures. Ask an agent to identify a project and its license in a temporary directory.

**Result:** The allowed root contained only a synthetic README. The model discovered the root and read the file.

---

### groq_mcp.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/groq_mcp.py` with fixtures. Let Groq read a sample README through a caller-owned FastMCP client.

**Result:** The supplied FastMCP client handled discovery and reading. It closed with the caller’s context.

---

### include_exclude_tools.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/include_exclude_tools.py` with fixtures. Find stays and restaurants with two separately filtered MCP servers.

**Result:** Both searches completed in one run. The maps detail and unrelated mutation functions stayed unavailable.

---

### include_tools.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/include_tools.py` with fixtures. Discover the allowed root, list files and read the license with only three tools.

**Result:** Only three allowed tools were offered. The agent discovered the directory, listed its contents and read the license.

---

### notion_mcp_agent.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/notion_mcp_agent.py` with fixtures. Use a Notion integration to find shared pages by title.

**Result:** The terminal loop searched by title and exited. No page editing tools reached the model.

---

### oxylabs.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/oxylabs.py` with fixtures. Discover a local Oxylabs MCP server and select a page reader for Gemini.

**Result:** Discovery used no model or tool invocation. The selected lookup reached the agent alone. An absent tool was rejected.

---

### parallel.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/parallel.py` with fixtures. Choose a web search or retrieve a specific page through Parallel MCP.

**Result:** Verified distinct search and fetch registrations, the optional bearer header and HTTP timeout values.

---

### protocol_mode.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/protocol_mode.py` with fixtures. Inspect Agno’s documentation tools under legacy or automatic protocol negotiation.

**Result:** Exercised discovery and one selected search under both protocol requests, then observed closed clients.

---

### structured_content.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/structured_content.py` with fixtures. Use a tool hook to inspect a DeepWiki result alongside the agent’s answer.

**Result:** A structured response reached the hook and the model. Text-only results took the fallback path.

---

### groq_mcp.py and include_tools.py

**Status:** PASS (local, 2026-12-25)

**Description:** Check imports in a development environment without the optional Groq package, then repeat the MCP scenarios with Groq available.

**Result:** The first cold check failed because both examples imported Groq before checking configuration. Both now load it in main. The in-process replay passed with both interpreters, using a cached Groq package for development. No live model or package server was contacted.

---

## Focused MCP clients, 25 December 2026

Both interpreters ran the clients with temporary state, scripted model calls and in-memory FastMCP servers. The checks included imports, missing keys, unavailable tools, skipped calls and tool failures. Network access and subprocess startup were blocked. Actual package startup, provider credentials, quotas and live schemas remain unverified.

### sequential_thinking.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/sequential_thinking.py` with fixtures. Use the Sequential Thinking MCP server for a two-item checklist, then compare the sectors and industries returned by YFinanceTools.

**Result:** The agent recorded two checklist entries, retrieved both profiles through a simulated ticker and rejected a lookup that returned an error string.

---

### peer_cash.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/peer_cash.py` with fixtures. Parse a read-only Peer Cash capabilities response into a structured list of platforms.

**Result:** Only the capabilities operation reached the model. The sample catalog parsed into a typed response with the expected asset. No account, wallet, transaction, order or real service was involved.

---

### getyoutubetranscript.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/getyoutubetranscript.py` with fixtures. Summarize three topics from captions and link to their start times.

**Result:** Help ran without connecting. Synthetic caption text and a missing-caption reply reached the model. Checked bearer configuration and invalid input rejection. No audio, video or live transcript was accessed.

---

### importly.py

**Status:** PASS (offline)

**Description:** Ran `python cookbook/91_tools/mcp/importly.py` with fixtures. Read a video title and duration or check the status of an existing metadata job.

**Result:** Discovery made no model or tool call. The sample metadata request returned a pending job and a separate status request returned its title and duration. Invalid arguments stopped before discovery. No media or real job was accessed.

---

## Database clients, 25 December 2026

Both development and demo interpreters passed import and missing-key checks. These offline runs used in-memory FastMCP, scripted model responses, synthetic toolbox-core manifests and a temporary SQLite translation of the sample SQL. Network and subprocess access were blocked. Neither environment included the real toolbox-core SDK. No live provider, database, container or package command was run.

### mcp_toolbox_for_db.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/mcp_toolbox_for_db.py` with fixtures. Choose a search toolset, a named tool or a function from the connected catalog.

**Result:** All three modes searched Basel. An extra booking operation in the fixture manifest stayed hidden. Missing manifests, skipped calls and tool failures stopped the run. Verified cleanup after failed discovery and filtering on reconnect.

---

### gibsonai.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/gibsonai.py` with fixtures. Discover Gibson MCP tools and select a schema reader for a sample project.

**Result:** Discovery ran without model calls. Only a selected synthetic schema reader reached the model. Creation commands and missing tools were rejected. The fixture checked the local executable arguments, skipped calls and tool errors.

---

### qdrant.py

**Status:** PASS (offline)

**Description:** Exercised `python cookbook/91_tools/mcp/qdrant.py --collection samples` with fixtures. Use Gemini to answer a question from an existing Qdrant collection.

**Result:** The synthetic `qdrant-find` tool returned a sample record to Gemini. Checked the collection, model and key handoff, absence of the store tool, missing search support, skipped calls and tool errors.

---
