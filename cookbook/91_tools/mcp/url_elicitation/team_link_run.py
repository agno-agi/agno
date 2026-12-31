"""Pause a team and route a calendar decision back to the member that asked."""

import asyncio
import os
import sys
from pathlib import Path

from _calendar_link import answer_link
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


async def main() -> None:
    Path("tmp").mkdir(exist_ok=True)
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("link_server.py").resolve())],
        env={"LINK_SERVER_PORT": os.getenv("LINK_SERVER_PORT", "8765")},
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["connect_calendar"],
        pause_on_elicitation=True,
    ) as tools:
        if "connect_calendar" not in tools.functions:
            raise RuntimeError("The local server did not provide connect_calendar.")
        connector = Agent(
            name="Calendar Agent",
            model="openai:gpt-6.1-terra",
            tools=[tools],
            tool_call_limit=1,
            instructions="""\
Call connect_calendar once. Let the tool handle the sign-in link.
Report whether the demo calendar connected or the user declined.""",
        )
        team = Team(
            name="Assistant Team",
            model="openai:gpt-6.1-terra",
            tool_call_limit=1,
            members=[connector],
            db=SqliteDb(db_file="tmp/mcp_team_link_run.db"),
            instructions="""\
Delegate the request to the Calendar Agent once.
Let the member's tool ask for details and relay its result.""",
        )

        response = await team.arun("Connect my calendar.")
        while response.is_paused:
            for requirement in response.active_requirements:
                print(f"{requirement.member_agent_name or team.name} asks:")
                answer_link(requirement)
            response = await team.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                requirements=response.requirements,
            )
        response.raise_for_status()
        calls = (
            response.member_responses[-1].tools if response.member_responses else None
        )
        if not calls or calls[-1].tool_call_error or not calls[-1].result:
            raise RuntimeError(
                "No result from connect_calendar. Run the example again."
            )
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
