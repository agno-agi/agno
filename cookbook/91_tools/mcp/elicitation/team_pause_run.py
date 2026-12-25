"""Pause a travel team and route each form answer back to the member that asked."""

import asyncio
import os
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.requirement import RunRequirement
from agno.team import Team
from agno.tools.mcp import MCPTools
from mcp import StdioServerParameters


def answer(requirement: RunRequirement) -> None:
    """Return this round's answers or decline the whole form."""
    if not requirement.user_input_schema:
        raise RuntimeError("Expected a trip form.")
    answers = {}
    for field in requirement.user_input_schema:
        value = input(f"{field.description}\n  {field.name} (or 'decline'): ").strip()
        if value.lower() == "decline":
            requirement.reject()
            return
        answers[field.name] = value
    # Agno validates the answers against the form when the run continues.
    requirement.provide_user_input(answers)


async def main() -> None:
    Path("tmp").mkdir(exist_ok=True)
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("pause_server.py").resolve())],
    )
    async with MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["plan_trip"],
        pause_on_elicitation=True,
    ) as tools:
        if "plan_trip" not in tools.functions:
            raise RuntimeError("The local server did not provide plan_trip.")
        planner = Agent(
            name="Trip Planner",
            model="openai:gpt-6.1-terra",
            tools=[tools],
            tool_call_limit=1,
            instructions="""\
Call plan_trip with the destination. Let the tool ask for trip details.
Report the itinerary it returns, or say the traveler declined.""",
        )
        team = Team(
            name="Travel Team",
            model="openai:gpt-6.1-terra",
            tool_call_limit=1,
            members=[planner],
            db=SqliteDb(db_file="tmp/mcp_team_pause_run.db"),
            instructions="""\
Delegate the request to the Trip Planner once.
Let the member's tool ask for details and relay its result.""",
        )

        response = await team.arun("Plan me a trip to Lisbon.")
        while response.is_paused:
            for requirement in response.active_requirements:
                print(f"{requirement.member_agent_name or team.name} asks:")
                answer(requirement)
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
            raise RuntimeError("No result from plan_trip. Run the example again.")
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
