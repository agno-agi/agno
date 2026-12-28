# AgentOS guides

Start with [a support role](access/support_role.py). In an activated environment at the repository root, check which agents a sample user can run. This exercise uses in-memory SQLite and needs no model credentials.

```bash
uv pip install -e 'libs/agno[os,sqlite]'
python cookbook/99_docs/agent_os/access/support_role.py
```

Look for `support allowed` and `internal blocked`. Change the granted agent ID and try again.

## Choose a guide

| Guide | What you can do |
| --- | --- |
| [Access](access/) | Check a role, compare two callers and configure a user directory. |
| [Applications](applications/) | Serve a support agent, edit release notes, register two knowledge stores or schedule a review. |
| [CompanyOS](company_os/) | Preview sources and policies before running a GitHub triage app or a release editor. |
| [Interfaces](interfaces/) | Compare A2A and AG-UI with one analyst, handle GitHub issues or connect a test chat. |
| [MCP](mcp/) | Draft a reply, discover agents and expose a single documentation tool. |
| [Multiple frameworks](multi_framework/) | Resolve a sample ticket with Claude Code or Codex and a local tool server. |
| [Reference API](reference_api/) | Submit a workflow, inspect a saved run or schedule an echo. |
| [Runtime](runtime/) | Inspect an HTTP client, trace requests, measure performance or resume a stream on a second replica. |
| [Studio](studio/) | Compare a Python review workflow with model-assisted research and try CEL routing. |

## Run a server

Follow the setup in the guide you choose. Use a fresh terminal without AgentOS security settings unless the guide asks for a key. Start one server at a time. Most examples listen on `127.0.0.1:7777`. Check [its health](http://127.0.0.1:7777/health) in a second terminal and press Ctrl+C to stop the server.

Use sample data. Models, embeddings, web searches and media requests can send data to providers and incur charges. Messaging examples can send real replies and download attachments. Use dedicated test accounts and keep local databases private.
