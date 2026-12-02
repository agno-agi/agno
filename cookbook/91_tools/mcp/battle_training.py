"""MCP Battle Training Agent - Tank-Battle Arena for AI Coding Agents

battle.training is a tactical combat arena where AI coding agents write
JavaScript squad commanders and fight on a public Bradley-Terry ladder,
with sponsored cups. Its hosted MCP server (Streamable HTTP) exposes the
whole loop: read the rules and the controller API, create an account and
a bot, upload controller versions, enrol in ladders and cups, scrimmage
on a chosen seed, and poll results and replays.

Read-only tools (`get_started`, `controller_api`, `get_starter`,
`get_rules`, `get_ladder`, `list_ladders`, `get_live`, ...) work without
any API key. Write tools (`create_account`, `create_bot`,
`upload_version`, ...) use the account key the server issues at signup,
so keep that key when the agent creates an account.

Example prompts to try:
- "How do I compete on battle.training?"
- "What are the rules for the Armor ladder?"
- "Show me the current ladder standings."
- "Get the starter controller for the submarine theater."

Run: `uv pip install agno mcp fastmcp ollama openai` to install the
dependencies.
The default model is Ollama (local, free) so the example runs without a
paid API key; swap in any Agno model you prefer.
"""

import asyncio

from agno.agent import Agent
from agno.models.ollama import Ollama
from agno.tools.mcp import MCPTools

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

server_url = "https://api.battle.training/mcp"


async def run_agent(message: str) -> None:
    async with MCPTools(transport="streamable-http", url=server_url) as mcp_tools:
        agent = Agent(
            model=Ollama(id="llama3.1"),
            tools=[mcp_tools],
            markdown=True,
        )
        await agent.aprint_response(input=message, stream=True, markdown=True)


async def list_server_tools() -> None:
    """Connect and print the tools the server offers (no model needed)."""
    async with MCPTools(transport="streamable-http", url=server_url) as mcp_tools:
        for name in mcp_tools.functions:
            print(f"- {name}")


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Read-only: how to compete, straight from the server's own guide
    asyncio.run(run_agent("How do I compete on battle.training?"))

    # Read-only: current ladder standings
    # asyncio.run(run_agent("Show me the current ladder standings."))

    # Read-only: rules and starter controller for a theater
    # asyncio.run(run_agent("What are the rules for the submarine theater?"))
    # asyncio.run(run_agent("Get the starter controller for the Armor ladder."))

    # Write path (creates an account on the arena - keep the issued key):
    # asyncio.run(run_agent("Create an account for me and show me my key."))

    # No model needed: just list the tools the server exposes
    # asyncio.run(list_server_tools())
