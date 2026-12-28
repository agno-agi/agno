# Context providers

From the repository root, install the dependencies and set `OPENAI_API_KEY`. Both examples make paid OpenAI calls. The provider reads the source and passes its answer back to the agent.

```bash
uv pip install -U "agno[mcp]" openai
python cookbook/99_docs/context/refund_policy.py
```

Look for a 30-day deadline and a citation to `refunds.md`. Try changing the deadline in the sample file text. The script creates and removes a temporary directory on each run.

## Read public pull requests

Use Python 3.11 or newer for the query timeout. Set `GITHUB_TOKEN` with read access to the public repository. The script connects to GitHub’s read-only MCP endpoint. It exposes only `list_pull_requests` to the provider and sends the results to OpenAI.

```bash
python cookbook/99_docs/context/github_mcp.py
```

Look for three recent open pull requests with titles and links. Try asking for a single pull request. For direct access to a server's tools, see the [time server example](../../12_context/02_web_and_mcp/time_server.py).
