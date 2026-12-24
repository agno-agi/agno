"""Start a local MCP server as a subprocess and ask for a sample forecast."""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py"))],
    )
    async with MCPTools(transport="stdio", server_params=server) as weather:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[weather],
            instructions="""Use the sample weather tools for the forecast and temperature.
Report the temperature in Celsius.""",
        )
        reply = await agent.arun(
            "What weather and temperature should I expect in Lisbon on Friday?"
        )
        reply.raise_for_status()
        used = {
            tool.tool_name for tool in reply.tools or [] if not tool.tool_call_error
        }
        if not {"get_weather", "get_temperature"}.issubset(used):
            raise SystemExit("The reply is missing a forecast or temperature lookup.")
        print(reply.content)


if __name__ == "__main__":
    asyncio.run(main())
