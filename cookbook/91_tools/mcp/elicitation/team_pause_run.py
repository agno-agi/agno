"""
Pause a Team's Run on Elicitation
=============================

Pause a team's run when a member's MCP tool asks the user for input, then continue it.

The MCP tool belongs to a member agent. With pause_on_elicitation=True, the
member's question pauses the member's run, and the team lifts it to the team
run: it arrives as a user input requirement stamped with the member that asked.
Answer it and call the team's acontinue_run: the team routes the answer back to
the member, whose tool sends it to the server. The server may ask again, which
pauses the team once more. The same works for a tool on the team itself.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.team import Team
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "pause_server.py"

# ---------------------------------------------------------------------------
# Create Team
# ---------------------------------------------------------------------------


async def run_team(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        pause_on_elicitation=True,
    ) as trip_tools:
        planner = Agent(
            name="Trip Planner",
            role="Plans trips with the plan_trip tool",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[trip_tools],
        )
        team = Team(
            name="Travel Team",
            members=[planner],
            model=OpenAIResponses(id="gpt-5.6-luna"),
            instructions="Delegate trip planning to the Trip Planner.",
            db=SqliteDb(db_file="tmp/mcp_team_pause_run.db"),
        )
        response = await team.arun(message)

        # Each question pauses the team's run; answer it and continue the team
        while response.is_paused:
            for requirement in response.active_requirements:
                print(f"\n{requirement.member_agent_name or team.name} asks:")
                answers = {}
                for field in requirement.user_input_schema or []:
                    prompt = f"{field.description}\n  {field.name} (or 'decline'): "
                    answers[field.name] = input(prompt).strip()
                if "decline" in answers.values():
                    requirement.reject()
                else:
                    requirement.provide_user_input(answers)
            response = await team.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                requirements=response.requirements,
            )
        print(response.content)


# ---------------------------------------------------------------------------
# Run Team
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_team("Plan me a trip to Lisbon."))
