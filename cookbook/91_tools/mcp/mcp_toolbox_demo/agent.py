"""Explore a hotel catalog with an interactive, search-only Toolbox agent."""

import asyncio
import os

from agno.agent import Agent


async def main() -> None:
    from agno.tools.mcp_toolbox import MCPToolbox

    searches = MCPToolbox(
        url="http://127.0.0.1:5001",
        toolsets=["hotel-management"],
        include_tools=[
            "search-hotels-by-name",
            "search-hotels-by-location",
            "find-hotels-by-tier-and-location",
        ],
    )
    try:
        await searches.connect()
        if not searches.functions:
            raise SystemExit("No hotel search tools. Check the demo server.")
        print("Search tools:", ", ".join(searches.functions))
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[searches],
            instructions="""\
Search the sample hotels by name, location or price tier.
Give the ID, name, location and tier for each match.
Explain that reservations cannot be changed in this chat.""",
        )
        print("Ask another search question or type exit.")
        await agent.acli_app(
            input="Find boutique hotels in Zurich.", emoji="", exit_on=["exit", "quit"]
        )
    finally:
        await searches.close()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    asyncio.run(main())
