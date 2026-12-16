# Renor MCP Memory

Long-term memory for an Agno agent through the [Renor](https://github.com/renorai/renor-engine)
MCP server.

Renor stores memory as plain Markdown in a folder you own (`VAULT_PATH`), so a
second agent process can recall a decision the first one saved.

## Cookbook

| File | MCP tools | Description |
|------|-----------|-------------|
| `agent_memory.py` | `remember`, `get_context`, `search_text`, `retrieve_memory` | Saves a decision in one run, recalls it in a second run |

## Setup

The server runs self-hosted over stdio with `npx -y renor-engine mcp`, so no
Renor account is needed.

- Node.js 22.16 or later (`node --version`)
- Python dependencies: `uv pip install "agno[mcp]" openai`
- `OPENAI_API_KEY` for the model call

The first server start downloads about 12 MB. Memory is written under
`cookbook/91_tools/renor/tmp/renor-vault` by default; set `RENOR_VAULT_PATH` to
use another folder.

## Run

```bash
python cookbook/91_tools/renor/agent_memory.py
```

The first run asks the agent to save the enterprise billing decision. The second
run opens a new MCP session against the same vault and asks when the change
starts. The second run has no chat history, so its answer can only come from
memory on disk.

## Tools

The default self-hosted tool set includes:

- `remember`: save a decision or fact, optionally as a `subject` / `predicate` / `object` triple
- `get_context`: recall memory relevant to a question
- `search_text`: find an exact phrase in saved memory
- `retrieve_memory`: look up a known subject or predicate

## Notes

- `VAULT_PATH` holds both the Markdown notes and the SQLite search index.
  Delete the folder to reset memory.
- Self-hosted search is keyword-based unless an embedding provider is configured.
