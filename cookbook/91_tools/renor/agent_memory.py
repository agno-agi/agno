"""
Renor MCP Memory
================

Give an Agno agent long-term memory that outlives a single run.

Renor is a memory server that speaks MCP and stores plain Markdown in a folder
you own (`VAULT_PATH`). This recipe runs it self-hosted over stdio with
`npx -y renor-engine mcp`, so no Renor account is needed. The first run asks
the agent to save a decision; the second run opens a new server process over
the same vault and recalls it, so the answer comes from disk instead of chat
history.

The server exposes `remember`, `get_context`, `search_text` and
`retrieve_memory`.

Prompts to try:
- "We are moving enterprise customers to annual billing from Q1. Save that decision."
- "What did we decide about enterprise billing, and when does it start?"

Setup: Node.js 22.16+ (the server's requirement), then
`uv pip install "agno[mcp]" openai`.
"""

import asyncio
import os
from pathlib import Path
from textwrap import dedent

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.mcp import MCPTools

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

# Renor keeps a Markdown ledger and a SQLite index under this folder.
# Delete it to start over with empty memory.
VAULT_PATH = os.environ.get(
    "RENOR_VAULT_PATH",
    str(Path(__file__).parent / "tmp" / "renor-vault"),
)

SERVER_COMMAND = "npx -y renor-engine mcp"

INSTRUCTIONS = dedent(
    """
    You are a product manager's assistant with access to Renor, a long-term
    memory server.

    When the user states a decision or a fact worth keeping beyond this
    conversation, call `remember` with the decision as a single `statement`,
    in plain words, and keep the reason when the user gives one.

    Before answering a question about earlier decisions or previous sessions,
    call `get_context` with the user's request, then answer from what it
    returns. If memory has nothing, say so instead of guessing.
    """
)


def create_agent(memory_tools: MCPTools) -> Agent:
    """Build an agent whose long-term memory is the Renor MCP server."""
    return Agent(
        model=OpenAIResponses(id="gpt-5.6-luna"),
        tools=[memory_tools],
        instructions=INSTRUCTIONS,
        markdown=True,
    )


async def run(message: str) -> None:
    """Open a fresh MCP session so each run reads memory from disk, not chat history."""
    # `env` is merged into the inherited environment, so `npx` still resolves via PATH.
    # `DO_NOT_TRACK` opts out of Renor's anonymous usage numbers for this recipe.
    async with MCPTools(
        command=SERVER_COMMAND,
        env={"VAULT_PATH": VAULT_PATH, "DO_NOT_TRACK": "1"},
    ) as memory_tools:
        await create_agent(memory_tools).aprint_response(message, stream=True)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(
        run(
            "We are moving enterprise customers to annual billing from Q1. Save that decision."
        )
    )
    asyncio.run(
        run("What did we decide about enterprise billing, and when does it start?")
    )
