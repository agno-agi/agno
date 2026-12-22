"""
Pause a Workflow's Team Step on Elicitation
=============================

Pause a workflow when a member of its step's team has an MCP tool that asks the user for input, then continue it.

The step runs a team, and the MCP tool belongs to the team's member. With
pause_on_elicitation=True, the member's question pauses the team's run, and the
workflow pauses with a step requirement that holds the question, stamped with the
member that asked. Answer it and call the workflow's acontinue_run: the workflow
routes the answer to the team, which routes it to the member, whose tool sends it
to the server. The server may ask again, which pauses the workflow once more. The
same works for a tool on the team itself.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.run.requirement import RunRequirement
from agno.team import Team
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow

SERVER = Path(__file__).parent / "pause_server.py"

# ---------------------------------------------------------------------------
# Create Workflow
# ---------------------------------------------------------------------------


def answer(requirement: RunRequirement) -> None:
    """Ask on the console for each field the tool's question has; 'decline' declines it."""
    answers = {}
    for field in requirement.user_input_schema or []:
        prompt = f"{field.description}\n  {field.name} (or 'decline'): "
        answers[field.name] = input(prompt).strip()
    if "decline" in answers.values():
        requirement.reject()
    else:
        requirement.provide_user_input(answers)


async def run_workflow(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        pause_on_elicitation=True,
    ) as trip_tools:
        planner = Agent(
            name="Trip Planner",
            role="Plans trips with the plan_trip tool",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[trip_tools],
            instructions="Plan trips with plan_trip. Do not ask the user for details in chat: the tool asks them.",
        )
        team = Team(
            name="Travel Team",
            members=[planner],
            model=OpenAIResponses(id="gpt-5.6-luna"),
            instructions="Delegate trip planning to the Trip Planner.",
        )
        workflow = Workflow(
            name="Team Trip Workflow",
            steps=[Step(name="Plan", team=team)],
            db=SqliteDb(db_file="tmp/mcp_workflow_team_pause_run.db"),
        )
        response = await workflow.arun(message)

        # Each question pauses the workflow on its team step; answer it and continue the workflow
        while response.is_paused:
            for step_requirement in response.step_requirements or []:
                if not step_requirement.needs_executor_resolution:
                    continue
                questions = []
                for data in step_requirement.executor_requirements or []:
                    requirement = (
                        RunRequirement.from_dict(data)
                        if isinstance(data, dict)
                        else data
                    )
                    if not requirement.is_resolved():
                        asker = requirement.member_agent_name or team.name
                        print(f"\nStep '{step_requirement.step_name}', {asker} asks:")
                        answer(requirement)
                    questions.append(requirement.to_dict())
                step_requirement.executor_requirements = questions
            response = await workflow.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                step_requirements=response.step_requirements,
            )
        print(response.content)


# ---------------------------------------------------------------------------
# Run Workflow
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(run_workflow("Plan me a trip to Lisbon."))
