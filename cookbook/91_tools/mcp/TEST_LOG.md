# Test Log

### parlayapi.py

**Status:** PASS (offline discovery and configuration)

On December 10, 2026 all six focused tests passed after merging the updated cookbook index. The default command listed the four discovery tools.

Rechecked on November 26, 2026 after incorporating the current main branch. All six focused tests passed with Python 3.12. The default command listed exactly four public tool names. Ruff checks and formatting passed for both example files.

**Description:** Agno 3.0.9 connects over stdio to the published parlayapi-mcp
0.3.7 package. The default discovers four read-only metadata tools without calling
ParlayAPI or a model. Private discovery exposes seven allowlisted tools with a
test-only key. Tests block TCP connections in the actual server subprocess and
verify credential isolation, server-version pinning, excluded mutation tools,
and agent configuration with model execution replaced by an inspection function.

**Result:** Six focused tests pass on Python 3.12 with MCP 2.2.0 and FastMCP
4.0.3. The default command and full repository `scripts/format.sh` and
`scripts/validate.sh` pass. Validation used mypy 2.1.0 and required the repository's
`types-regex` development dependency. Checks ran in a full verification worktree;
formatting changed no contribution files and one unrelated existing test's layout.
No live data request, model inference or unrelated runtime test suite was run.

```bash
python -m pytest -q --noconftest cookbook/91_tools/mcp/test_parlayapi.py
python cookbook/91_tools/mcp/parlayapi.py
ruff format --check cookbook/91_tools/mcp/parlayapi.py cookbook/91_tools/mcp/test_parlayapi.py
ruff check cookbook/91_tools/mcp/parlayapi.py cookbook/91_tools/mcp/test_parlayapi.py
bash scripts/format.sh
bash scripts/validate.sh
```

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
