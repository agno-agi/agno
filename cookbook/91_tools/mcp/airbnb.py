"""Search for a weekend stay in Barcelona using a local Airbnb MCP server."""

import asyncio
import os
from datetime import date, timedelta

from agno.agent import Agent
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    today = date.today()
    friday = today + timedelta(days=(4 - today.weekday()) % 7 + 14)
    sunday = friday + timedelta(days=2)
    server = StdioServerParameters(
        command="npx.cmd" if os.name == "nt" else "npx",
        args=["--offline", "--no-install", "@openbnb/mcp-server-airbnb"],
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["airbnb_search"],
        timeout_seconds=30,
    ) as listings:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[listings],
            tool_call_limit=1,
            instructions="""Use airbnb_search once and summarize up to three results.
Report only prices and links returned by the tool. Say when no stays are available.""",
        )
        result = await agent.arun(
            f"Find stays for two adults in Barcelona from {friday} to {sunday}."
        )
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise SystemExit(
                "No successful tool call. Check the local MCP installation and search availability."
            )
        print(f"Barcelona, {friday} to {sunday}")
        print(result.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY before running this example.")
    asyncio.run(main())
