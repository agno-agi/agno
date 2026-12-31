"""Answer a booking form while a team member's MCP call is open."""

import asyncio
import os
import sys
from pathlib import Path

from _booking import ask_for_booking
from agno.agent import Agent
from agno.team import Team
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py").resolve())],
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["book_table"],
        protocol_mode="legacy",
        elicitation_handler=ask_for_booking,
        # Allow time for a person to answer in the terminal.
        timeout_seconds=300,
    ) as tools:
        if "book_table" not in tools.functions:
            raise RuntimeError("The local server did not provide book_table.")
        booker = Agent(
            name="Booking Agent",
            model="openai:gpt-6.1-terra",
            tools=[tools],
            tool_call_limit=1,
            instructions="""\
Call book_table with the restaurant name. Let the tool ask for details.
Report the demo booking, decline or cancellation returned by the tool.""",
        )
        team = Team(
            name="Concierge Team",
            model="openai:gpt-6.1-terra",
            tool_call_limit=1,
            members=[booker],
            instructions="""\
Delegate the request to the Booking Agent once.
Let the member's tool ask for details and relay its result.""",
        )

        response = await team.arun("Book me a table at Luigi's.")
        response.raise_for_status()
        calls = (
            response.member_responses[-1].tools if response.member_responses else None
        )
        if not calls or calls[-1].tool_call_error or not calls[-1].result:
            raise RuntimeError("No result from book_table. Run the example again.")
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
