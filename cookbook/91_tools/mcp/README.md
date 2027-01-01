# MCP Agents using Agno

Model Context Protocol (MCP) gives Agents the ability to interact with external systems through a standardized interface. Using Agno's MCP integration, you can build Agents that can connect to any MCP-compatible service.

## Examples in this Directory

1. Filesystem Agent (`filesystem.py`)

This example demonstrates how to create an agent that can explore, analyze, and provide insights about files and directories on your computer.

2. GitHub Agent (`github.py`)

This example shows how to create an agent that can explore GitHub repositories, analyze issues, pull requests, and more.

3. BGPT Agent (`bgpt.py`)

This example connects to the hosted BGPT MCP server for evidence-grounded scientific paper search. No local server required; free tier works without an API key.

4. Groq with Llama using MCP (`groq_mcp.py`)

This example uses the file system MCP agent with Groq running the Llama 3.3-70b-versatile model.

5. Include/Exclude Tools (`include_exclude_tools.py`)

This example shows how to include and exclude tools from the MCP agent. This is useful for reducing the number of tools available to the agent, or for focusing on a specific set of tools.

6. Multiple MCP Servers (`multiple_servers.py`)

This example shows how to use multiple MCP servers in the same agent. 

7. Sequential Thinking (`sequential_thinking.py`)

This example shows how to use the MCP agent to perform sequential thinking.

8. Airbnb Agent (`airbnb.py`)

This example shows how to create an agent that uses MCP and Gemini 2.5 Pro to search for Airbnb listings.

9. Structured Content Agent (`structured_content.py`)

This example connects to the hosted DeepWiki MCP server (public, no API key) to answer questions about GitHub repositories. It shows how a tool's `structuredContent` is preserved on `ToolResult.metadata["structured_content"]` and read back through a tool hook.

10. Unstructured Transform Agent (`unstructured_transform.py`)

This example connects an Agno agent to the hosted Unstructured Transform MCP server to partition, enrich, chunk, and embed 60+ document formats (PDFs, Office docs, HTML, images, email, CSV, and more). Combines Transform's four MCP tools with a small local `upload_file` tool so the agent orchestrates the full request-upload-run-poll-download flow end-to-end. Uses `mcp-remote` for browser-based OAuth on first run.

11. emem Agent (`emem.py`)

This example connects to the hosted emem MCP server (public, no API key) for shared, signed memory of the physical world. It shows an agent answering a plain-language question about a place by calling emem's MCP tools directly.

12. Peer Cash Agent (`peer_cash.py`)

This example connects to the published Peer Cash MCP server to discover fiat payout rails, read market-rate estimates, prepare unsigned Base USDC cash-outs, and track their order state. Wallet custody stays outside the agent: the server never accepts private keys, signs transactions, or broadcasts them.

13. Protocol Mode (`protocol_mode.py`)

This example shows how to choose which MCP protocol era `MCPTools` negotiates. The default `"legacy"` keeps the session-based era, where the connection is long-lived and `is_alive()` pings it. `"auto"` negotiates the newest era both sides support; the 2026-07-28 era is sessionless, so requests are self-contained and there is no connection to keep alive. Keep `"legacy"` for a server that gates access on initialize, holds per-session state, or pushes `elicitation/create` during an open call. Elicitation through `InputRequiredResult` works on `"auto"`.

14. Magic Hour Agent (`magic_hour.py`)

This example connects to Magic Hour's hosted MCP server to create images and videos. It shows bearer authentication, long-running render handling, reuse of project IDs after timeouts, and exact output URL retrieval.

15. GetYouTubeTranscript Agent (`getyoutubetranscript.py`)

This example connects to GetYouTubeTranscript's hosted MCP server to read and research YouTube videos: transcripts in any caption language a video has, YouTube search, and channel and playlist data. It shows bearer authentication and quoting with timestamps.

16. Importly Agent (`importly.py`)

This example connects to Importly's hosted MCP server to turn any video or audio link - YouTube, TikTok, X, podcasts and 1000+ other sites - into a downloadable file, a timestamped transcript, or full metadata. It shows bearer authentication, async jobs the agent polls, and paging through a playlist, channel or podcast feed.

17. Elicitation (`elicitation/`)

This example shows how to answer an MCP server's request for user input mid tool call. A local server's `book_table` tool asks for a party size and time, and the `elicitation_handler` passed to `MCPTools` answers on the console, or declines.

18. Tasks (`tasks/`)

This example shows how to wait for a slow MCP tool that the server runs as a task. With `enable_tasks=True`, `MCPTools` polls the task for up to `task_timeout_seconds` and cancels it on the server if the wait runs out or the run is cancelled. `task_with_input.py` shows a task that stops to ask the user a question through `elicitation_handler`, then carries on. Requires `pip install 'agno[mcp-tasks]'` and `protocol_mode="auto"`.

17. Vestige Safety Kernel & Causal Proof Agent (`vestige.py`)

This example connects an Agno agent to [Vestige](https://github.com/samvallad33/vestige) over local stdio MCP (`vestige-mcp`), pairing deterministic Rust pre-execution rule enforcement with causal graph root-cause tracing (`causal_walk`), signed safety receipts (`precedent`), and a tamper-evident BLAKE3 audit ledger.

## Getting Started

### Prerequisites

Install Python 3.11 or newer. The Peer Cash example also requires Node.js 22 or
newer with `npx` available on your `PATH`.

Install the required Python dependencies:

```bash
uv pip install "agno[mcp]" openai
```

Export your API keys:

```bash
export OPENAI_API_KEY="your_openai_api_key"
```

> For the GitHub example, create a Github PAT following [these steps](https://github.com/modelcontextprotocol/servers-archived/tree/main/src/github#setup).

### Run the Examples

```bash
python filesystem.py
python github.py
python bgpt.py
python structured_content.py
python unstructured_transform.py
python emem.py
python peer_cash.py
python magic_hour.py
python getyoutubetranscript.py
python vestige.py
```

## How It Works

These examples use Agno to create agents that leverage MCP servers. The MCP servers provide standardized access to different data sources (filesystem, GitHub), and the agents use these servers to answer questions and perform tasks.

The workflow is:
1. Agent receives a query from the user
2. Agent determines which MCP tools to use
3. Agent calls the appropriate MCP server to get information
4. Agent processes the information and provides a response

## Customizing

You can modify these examples to:
- Connect to different MCP servers
- Change the agent's instructions
- Add additional tools
- Customize the agent's behavior

## More Information

- Read more about [MCP](https://modelcontextprotocol.io/introduction)
- Read about [Agno's MCP integration](https://docs.agno.com/tools/mcp/overview)
