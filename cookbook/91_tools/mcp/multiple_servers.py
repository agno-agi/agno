"""Combine a calendar over Streamable HTTP with a weather server over stdio."""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    weather_server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).parent / "local_server" / "server.py")],
    )
    async with (
        MCPTools(
            transport="streamable-http",
            url="http://127.0.0.1:8000/mcp",
            include_tools=["get_events"],
        ) as calendar,
        MCPTools(
            transport="stdio",
            server_params=weather_server,
            include_tools=["get_weather"],
        ) as weather,
    ):
        planner = Agent(
            model="openai:gpt-6.1-terra",
            tools=[calendar, weather],
            instructions="""Check the workshop calendar and the sample forecast.
Explain how the weather affects the event and suggest a backup plan.""",
        )
        reply = await planner.arun(
            "Should we move Friday's workshop in Lisbon indoors?"
        )
        reply.raise_for_status()
        used = {
            tool.tool_name for tool in reply.tools or [] if not tool.tool_call_error
        }
        if not {"get_events", "get_weather"}.issubset(used):
            raise SystemExit(
                "The plan needs both the calendar and the forecast. Check the tool calls."
            )
        print(reply.content)


if __name__ == "__main__":
    asyncio.run(main())
