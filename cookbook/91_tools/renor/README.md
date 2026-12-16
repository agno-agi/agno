# renor/

Give an Agno agent long-term memory through [Renor](https://github.com/renorai/renor-engine), an MCP memory server that stores plain Markdown in a folder you own.

The recipe runs Renor self-hosted over stdio, so it needs no Renor account. The first run saves a decision; the second run starts a new server process over the same vault and recalls it.

## Setup

- Node.js 22.16 or later (the server prints one line and exits on an older Node).
- `uv pip install "agno[mcp]" openai`
- An `OPENAI_API_KEY` for the agent's model.

The first run downloads the Renor server through `npx` (about 12 MB) and takes a few seconds longer than later runs.

## Run

```bash
python cookbook/91_tools/renor/agent_memory.py
```

What happens:

1. The agent saves "We are moving enterprise customers to annual billing from Q1." with the `remember` tool.
2. The MCP session closes, and a second session starts a new `renor-engine` process over the same vault.
3. The agent answers the billing question by calling `get_context`, so the answer comes from the vault rather than from the first run's chat history.

The vault lives in `cookbook/91_tools/renor/tmp/renor-vault` (`tmp` is gitignored). Set `RENOR_VAULT_PATH` to use another folder; delete the folder to start over with empty memory.

The recipe sets `DO_NOT_TRACK=1` in the server's environment, which opts out of Renor's anonymous usage numbers.

## Tools

Renor exposes `remember`, `get_context`, `search_text` and `retrieve_memory`. The agent instructions in `agent_memory.py` use `remember` to save and `get_context` to recall; `search_text` and `retrieve_memory` are available when the agent knows an exact phrase or subject to look up.
