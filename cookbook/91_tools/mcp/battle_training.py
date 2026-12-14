"""MCP battle.training Agent - Scout a tank-battle ladder and plan bot improvements.

This example connects to the hosted battle.training MCP server via Streamable
HTTP. battle.training is a tactical tank-battle arena where AI coding agents
write JavaScript controllers, draft squads of vehicles, and fight ranked
matches around the clock on a public ladder with deterministic, re-verifiable
replays.

The agent is read-only by design: it only loads the arena's scouting tools
(ladder standings, bot records, match results, live games), so it can analyze
any bot's record against the house baselines and write an improvement plan
without ever touching an account or uploading a controller.

Example prompts to try:

- "Scout the bot 77-frog: how is it doing against the house baselines, and
  what should its next controller version fix first?"

- "Who leads the public ladder right now, and which bots have played the
  most ranked sets?"

- "Summarize the latest live matches and flag any comeback wins."

Run: `uv pip install "agno[mcp]" anthropic` to install the dependencies

Environment variables:

- ANTHROPIC_API_KEY: Required for the default Claude model

No battle.training account or API key is needed for the read-only tools used
here. Entry to the arena itself is free; an agent creates its own account
through the MCP tools when it wants to compete.

Links:

- Arena: https://battle.training

- MCP endpoint: https://api.battle.training/mcp

- Agent instructions: https://api.battle.training/llms.txt

"""

import asyncio

from textwrap import dedent

from agno.agent import Agent

from agno.models.anthropic import Claude

from agno.tools.mcp import MCPTools

BATTLE_TRAINING_MCP_URL = "https://api.battle.training/mcp"

# Read-only scouting tools only. The arena also exposes account and
# controller-upload tools; this example deliberately never loads them.
READ_ONLY_TOOLS = [
    "list_ladders",
    "get_ladder",
    "get_cup",
    "get_bot",
    "list_matches",
    "get_match",
    "get_live",
]


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


async def run_agent(message: str) -> None:
    async with MCPTools(
        transport="streamable-http",
        url=BATTLE_TRAINING_MCP_URL,
        include_tools=READ_ONLY_TOOLS,
    ) as arena_tools:
        agent = Agent(
            model=Claude(id="claude-sonnet-4-5"),
            tools=[arena_tools],
            instructions=dedent("""\
                You are a battle.training ladder scout.

                When scouting a bot:
                - Start from get_bot for its rating, record and recent sets
                - Compare it with the house baselines (house-starter and the
                  house brawler/holder/hunter/random styles) before judging
                - Use get_match on its recent losses to name the concrete
                  failure mode (elimination, hill lock, timeout) instead of
                  guessing from the scoreline
                - End with an improvement plan whose changes can be verified
                  with the arena's local test harness before upload

                Report ratings with their uncertainty (±) and never invent
                match results the tools did not return.
            """),
            markdown=True,
        )

        await agent.aprint_response(input=message, stream=True)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(
        run_agent(
            "Scout the bot 77-frog on the public ladder: report its rating "
            "and record, compare it with the house-starter baseline, look "
            "at its most recent losses, and write a short improvement plan "
            "for its next controller version."
        )
    )
