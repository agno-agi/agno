"""Pause a workflow on its Connect step and send the calendar decision back."""

import asyncio
import os
import sys
from pathlib import Path

from _calendar_link import answer_link
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.run.requirement import RunRequirement
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow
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
        workflow = Workflow(
            name="Calendar Workflow",
            steps=[Step(name="Connect", agent=connector, max_retries=0)],
            db=SqliteDb(db_file="tmp/mcp_workflow_link_run.db"),
        )

        response = await workflow.arun("Connect my calendar.")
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
                        print(f"{step.step_name} step asks:")
                        answer_link(requirement)
                    questions.append(requirement.to_dict())
                step.executor_requirements = questions
            response = await workflow.acontinue_run(
                run_id=response.run_id,
                session_id=response.session_id,
                step_requirements=response.step_requirements,
            )
        response.raise_for_status(expected_steps=["Connect"])
        step_run = (
            response.step_executor_runs[-1] if response.step_executor_runs else None
        )
        if not isinstance(step_run, RunOutput):
            raise RuntimeError("The workflow did not run its step.")
        calls = step_run.tools
        if not calls or calls[-1].tool_call_error or not calls[-1].result:
            raise RuntimeError(
                "No result from connect_calendar. Run the example again."
            )
        print(response.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this example.")
    asyncio.run(main())
