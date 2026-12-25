"""Resolve a workflow step's questions through its team and back to the trip planner."""

import asyncio
import os
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.requirement import RunRequirement
from agno.run.team import TeamRunOutput
from agno.team import Team
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow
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
            instructions="""\
Delegate the request to the Trip Planner once.
Let the member's tool ask for details and relay its result.""",
        )
        workflow = Workflow(
            name="Team Trip Workflow",
            steps=[Step(name="Plan", team=team, max_retries=0)],
            db=SqliteDb(db_file="tmp/mcp_workflow_team_pause_run.db"),
        )

        response = await workflow.arun("Plan me a trip to Lisbon.")
        while response.is_paused:
            for step in response.step_requirements or []:
                if not step.needs_executor_resolution:
                    continue
                # Workflow steps store their executor's questions as dictionaries.
                questions = []
                for data in step.executor_requirements or []:
                    requirement = (
                        RunRequirement.from_dict(data)
                        if isinstance(data, dict)
                        else data
                    )
                    if not requirement.is_resolved():
                        asker = requirement.member_agent_name or team.name
                        print(f"{step.step_name} step, {asker} asks:")
                        answer(requirement)
                    questions.append(requirement.to_dict())
                step.executor_requirements = questions
            response = await workflow.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                step_requirements=response.step_requirements,
            )
        response.raise_for_status(expected_steps=["Plan"])
        step_run = (
            response.step_executor_runs[-1] if response.step_executor_runs else None
        )
        if not isinstance(step_run, TeamRunOutput):
            raise RuntimeError("The workflow did not run its step.")
        calls = (
            step_run.member_responses[-1].tools if step_run.member_responses else None
        )
        if not calls or calls[-1].tool_call_error or not calls[-1].result:
            raise RuntimeError("No result from plan_trip. Run the example again.")
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
