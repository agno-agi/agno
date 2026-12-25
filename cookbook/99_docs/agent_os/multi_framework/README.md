# Run support agents through AgentOS

Use [the local support tools](#serve-support-tools-over-mcp) to try a separate MCP server with sample data.

[Draft a support reply](codex_support.py) from a sample ticket, then ask about the same order using the saved session. See [Run Codex](https://docs.agno.com/agent-os/multi-framework/codex) for the walkthrough.

From the Agno repository root, activate a Python 3.12 environment. Use an existing Codex login or set `OPENAI_API_KEY` in your shell. Model requests can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite]' 'openai-codex==0.162.1'
python cookbook/99_docs/agent_os/multi_framework/codex_support.py
```

Keep this unauthenticated service on loopback. The native Codex runtime uses read-only permissions and denies requests for additional permissions. This local process runs on your machine. Use sample tickets only.

In a second terminal, send a ticket. Look for an answer about delivery tomorrow, then copy the run ID from the event stream.

```bash
curl -fsSN http://127.0.0.1:7777/agents/support-agent/runs \
  -F 'message=Ticket T-100: the customer asks why order O-100 has not arrived. It shipped yesterday and is due tomorrow. Draft a short reply. Do not use tools.' \
  -F 'session_id=support-demo' \
  -F 'stream=true'
```

Read the saved result. Check for `COMPLETED` before sending a follow-up.

```bash
RUN_ID="paste-the-run-id"
curl -fsS "http://127.0.0.1:7777/agents/support-agent/runs/$RUN_ID?session_id=support-demo"
```

Reuse the same session ID. Expect the answer to mention O-100.

```bash
curl -fsSN http://127.0.0.1:7777/agents/support-agent/runs \
  -F 'message=Which order were we discussing?' \
  -F 'session_id=support-demo' \
  -F 'stream=true'
```

Press Ctrl+C to stop the service. Sessions persist in `tmp/codex-support/runs.db` under the directory where you started the script. Use a new session ID to try a different order. Codex can retain native thread files and authentication separately.

## Serve support tools over MCP

[Support tools](support_tools.py) exposes two read operations and a note writer. Run it in a private local environment with sample data. The server needs no model key. It listens on `127.0.0.1:8001/mcp`. The first saved note creates `data/support-tools.db` under your working directory. Use a fresh directory for the data or make sure that path is unused.

```bash
uv pip install "mcp>=2,<3"
python cookbook/99_docs/agent_os/multi_framework/support_tools.py
```

Connect a local MCP client and call `get_ticket` with `ticket_id=T-100`. Pass the returned `order_id` to `get_order`. Expect delivery tomorrow. Try an unknown order to see an error.

To try a write, call `save_note` with `operation_id=note-100`, `ticket_id=T-100` and `note=Delivery tomorrow`. Repeat it. Both calls should return the same receipt. Change just the text to see a conflict. Use a new operation ID for another note.

[Connect your tools](https://docs.agno.com/agent-os/multi-framework/tools) shows how to enable the tools in Claude or Codex. This requires a separate client configuration. The Codex service above uses no tools by default. Model requests may incur charges. Enabling the note tool gives the client write access to the fixture even with a read-only local workspace. Stop both services with Ctrl+C.

## Try the same ticket with Claude

Stop the other service before starting [claude_support.py](claude_support.py). Use a dedicated Python 3.12 environment and `ANTHROPIC_API_KEY` or a test Claude login. Use only sample tickets. The service has no caller authentication, can make paid requests and stores runs in `data/claude/runs.db`. The Claude SDK also uses local transcript files.

```bash
uv pip install -e 'libs/agno[os,sqlite]' 'claude-agent-sdk==0.2.165'
python cookbook/99_docs/agent_os/multi_framework/claude_support.py
```

Repeat the first ticket request above with a fresh session ID. Look for a reply based on the supplied order details and a completion event. Built-in tools are disabled. Try a follow-up in the same session before stopping with Ctrl+C.

## Validate a shipping quote with Claude

[Claude shipping](claude_shipping.py) uses no built-in tools and needs no server. From the repository root, use a Python 3.12 environment with a Claude login or `ANTHROPIC_API_KEY`. This makes a paid request. Keep the sample order fictional. The script uses an empty temporary working directory. The Claude SDK can retain its own local session data.

```bash
uv pip install -e libs/agno 'claude-agent-sdk==0.2.165'
python cookbook/99_docs/agent_os/multi_framework/claude_shipping.py
```

Look for a zero-dollar fee and an explanation. Change `subtotal` to `99` to check the five-dollar rate. The script verifies the run status, checks that the response is a `ShippingAnswer` and compares its fee with the shipping rule. The [structured output guide](https://docs.agno.com/agent-os/multi-framework/structured-output) also shows how to use a schema over HTTP.
