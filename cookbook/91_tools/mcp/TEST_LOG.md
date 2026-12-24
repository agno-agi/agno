# Test Log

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

### Pending

**Status:** NOT RUN

**Description:** Tests for this cookbook directory have not been executed yet in this workspace.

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
