# Serve Agno Assist

[Agno Assist](agno_assist.py) answers questions about Agno using the documentation MCP server. AgentOS gives it a local HTTP API and stores its sessions and traces in `tmp/agent_os.db`.

## Start the server

Run from the repository root in an activated environment. To ask a question, set `OPENAI_API_KEY` in the server terminal before starting. Discovery works without a key.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai mcp
python cookbook/05_agent_os/00_quickstart/agno_assist.py
```

Leave the server running. In another terminal, inspect its configuration.

```bash
curl -fsS http://127.0.0.1:7777/config
```

Look for `agno-assist` in `agents`. That ID goes in the URL for a run. You can also browse the [API explorer](http://127.0.0.1:7777/docs) and [schema](http://127.0.0.1:7777/openapi.json).

## Ask a question

This request uses OpenAI and can search `https://docs.agno.com/mcp`. Model calls can incur charges. Use sample questions without private data.

```bash
curl -fsS http://127.0.0.1:7777/agents/agno-assist/runs \
  -F 'message=How do I enable learning on an Agno agent?' \
  -F 'session_id=learning-demo' \
  -F 'stream=false'
```

Read the answer in `content` and look for documentation searches in `tools`. Keep the session ID and change the message to `How do I give it its own database?` to ask a follow-up.

```bash
curl -fsS http://127.0.0.1:7777/sessions/learning-demo
```

Press Ctrl+C in the server terminal. Next, [serve an agent, team, workflow and knowledge base together](../01_getting_started/).
