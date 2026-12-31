# Use AgentOS with MCP

Use two terminals. Keep the server running in one and send requests from the other. The examples that call OpenAI or external documentation tools can incur charges and send questions to a provider.

Run from the repository root in an activated environment. See [server setup](../#run-a-server) for the local address and shutdown instructions.

## Draft a customer update over MCP

[Serve the support agent](support_mcp.py) on a trusted machine. This local server has no authentication. Leave `AGNO_TELEMETRY` unset to use the individual telemetry settings. Set `OPENAI_API_KEY` before requesting a draft.

```bash
uv pip install -e "libs/agno[os,mcp,openai]"
python cookbook/99_docs/agent_os/mcp/support_mcp.py
```

Connect a Streamable HTTP client to `http://127.0.0.1:7777/mcp`. Call `get_agentos_config` and find `support`. Call `run_agent` with `agent_id` set to `support` and `message` set to “Exports are failing. We are investigating. Draft a customer update.” This sends the prompt to OpenAI and can incur charges. The agent has no delivery tool.

## Discover agents over MCP

Use a dedicated local instance. Set the same private `OS_SECURITY_KEY` in both terminals and set `OPENAI_API_KEY` for the client. The server stores data in `tmp/mcp_basic.db`. The client sends the server configuration to its model and can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite,mcp]' openai
python cookbook/05_agent_os/14_mcp/basic.py
```

In the second terminal, check that the request without credentials returns 401. If it succeeds, stop and check the server's security key before continuing.

```bash
curl -i http://127.0.0.1:7777/config
python cookbook/99_docs/agent_os/mcp/inspect_agentos.py
```

Look for the Operations Agent and its ID, `operations-agent`. Only `get_agentos_config` is available to the client agent. Try asking for just the IDs. The key itself grants broader access, so keep it private. Stop the server with Ctrl+C.

## A documentation assistant over MCP

[Serve a documentation assistant](mcp_server.py) for the [MCP guide](https://docs.agno.com/agent-os/mcp/mcp). Set `OPENAI_API_KEY`. The server connects to the public Agno Docs MCP server for search. Questions can incur model charges. SQLite persists sessions under `tmp/docs_agent.db`. Only send public sample questions.

```bash
uv pip install -e 'libs/agno[os,mcp,sqlite]' openai
python cookbook/99_docs/agent_os/mcp/mcp_server.py
```

Open the [server card](http://127.0.0.1:7777/mcp/server-card). The default tools include `run_agent`. Connect your MCP client to `http://127.0.0.1:7777/mcp` and ask `docs-agent` how to give an agent a tool. Check the source link in the answer.

Stop the server. Run it again to publish a single tool called `ask_docs`. It takes a `message` and needs no agent ID.

```bash
python cookbook/99_docs/agent_os/mcp/mcp_server.py --as-tool
```
