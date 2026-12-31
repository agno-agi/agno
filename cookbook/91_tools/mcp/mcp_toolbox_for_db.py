"""Compare a Toolbox manifest filter with a single named database lookup."""

import asyncio
import os
from argparse import ArgumentParser

from agno.agent import Agent


async def main(single_tool: bool, manual: bool) -> None:
    from agno.tools.mcp_toolbox import MCPToolbox

    searches = ["search-hotels-by-location", "search-hotels-by-name"]
    toolbox = MCPToolbox(
        url="http://127.0.0.1:5001",
        toolsets=None if single_tool else ["hotel-management"],
        tool_name=searches[0] if single_tool else None,
        include_tools=searches[:1] if single_tool else searches,
    )
    try:
        await toolbox.connect()
        if searches[0] not in toolbox.functions:
            raise SystemExit("Check the local hotel search toolset.")
        # A manual lookup returns a registered Agno function, ready for the agent.
        tools = [await toolbox.load_tool(searches[0])] if manual else [toolbox]
        print(
            "Available tools:", searches[0] if manual else ", ".join(toolbox.functions)
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=tools,
            tool_call_limit=1,
            instructions="""\
Look up hotels by location. List each ID, name and price tier.
Treat the results as sample records, not current availability.""",
        )
        result = await agent.arun("Which hotels are in Basel?")
        result.raise_for_status()
        if not result.tools or any(call.tool_call_error for call in result.tools):
            raise SystemExit("The hotel search failed or was skipped.")
        print(result.content)
    finally:
        await toolbox.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--manual",
        action="store_true",
        help="Select a function from the connected search toolset.",
    )
    mode.add_argument(
        "--single-tool", action="store_true", help="Expose only the location lookup."
    )
    args = parser.parse_args()
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    asyncio.run(main(args.single_tool, args.manual))
