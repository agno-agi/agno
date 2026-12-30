"""
Pause a Workflow on a Link
=============================

Pause a workflow when its step's MCP tool asks the user to open a link, then continue it.

With pause_on_elicitation=True, the step agent's connect_calendar tool pauses
the agent's run with a url_action requirement, and the workflow pauses with a
step requirement that holds it. Show the link, let the user open it, then call
confirm() to have the tool retry, or reject() to decline, and continue the
workflow: it routes the reply back to the step's agent. The server decides
whether the step is complete: link_server.py serves a sign-in page on
127.0.0.1:8765 and asks again until the user has pressed Connect there.
"""

import asyncio
import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.run.requirement import RunRequirement
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow

SERVER = Path(__file__).parent / "link_server.py"

# ---------------------------------------------------------------------------
# Create Workflow
# ---------------------------------------------------------------------------


def ask_continue_or_decline() -> bool:
    """True to continue, False to decline: the user must choose one explicitly."""
    while True:
        choice = (
            input("  Type 'continue' once you are done, or 'decline': ").strip().lower()
        )
        if choice in ("continue", "decline"):
            return choice == "continue"


async def run_workflow(message: str) -> None:
    async with MCPTools(
        command=f"{sys.executable} {SERVER}",
        pause_on_elicitation=True,
    ) as calendar_tools:
        connector = Agent(
            name="Calendar Agent",
            model=OpenAIResponses(id="gpt-5.6-luna"),
            tools=[calendar_tools],
            instructions="Connect the user's calendar with connect_calendar right away.",
        )
        workflow = Workflow(
            name="Calendar Workflow",
            steps=[Step(name="Connect", agent=connector)],
            db=SqliteDb(db_file="tmp/mcp_workflow_link_run.db"),
        )
        response = await workflow.arun(message)

        while response.is_paused:
            for step_requirement in response.step_requirements or []:
                if not step_requirement.needs_executor_resolution:
                    continue
                print(f"\nStep '{step_requirement.step_name}' asks:")
                questions = []
                for data in step_requirement.executor_requirements or []:
                    requirement = (
                        RunRequirement.from_dict(data)
                        if isinstance(data, dict)
                        else data
                    )
                    if requirement.needs_url_action:
                        # Shown, not opened: the user opens the link themselves
                        for link in requirement.tool_execution.url_requests or []:
                            print(f"{link['message']}\n  Open: {link['url']}")
                        if ask_continue_or_decline():
                            requirement.confirm()
                        else:
                            requirement.reject()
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
    asyncio.run(run_workflow("Connect my calendar."))
