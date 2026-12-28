"""Decide whether a delegated team member may use the sample weather tool."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.requirement import RunRequirement
from agno.team import Team
from agno.tools import tool
from agno.workflow import (
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


@tool(requires_confirmation=True)
def sample_weather(city: str) -> str:
    """Read a fictional weather report."""
    print("Reading the sample for", city)
    return f"{city}: Light rain."


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Summary: {step_input.previous_step_content}")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        agent = Agent(
            name="Weather",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[sample_weather],
            instructions="""\
Call sample_weather once for the requested city.
If the reviewer declines, stop without trying again.
""",
        )
        team = Team(
            name="Weather desk",
            model="openai:gpt-6.1-terra",
            db=db,
            members=[agent],
            instructions="""\
Delegate the weather question to Weather. Use only its response.
If the lookup is declined, report the decision and stop.
""",
        )
        workflow = Workflow(
            name="Weather review",
            db=db,
            steps=[
                Step(name="Weather team", team=team, max_retries=0),
                Step(name="Report", executor=report),
            ],
        )
        result = workflow.run("What is the sample weather in Tokyo?")

        if result.is_paused:
            if not result.step_requirements:
                raise RuntimeError("Missing review requirement.")
            active = result.step_requirements[-1]
            decisions = []
            for item in active.executor_requirements or []:
                request = (
                    RunRequirement.from_dict(item) if isinstance(item, dict) else item
                )
                if request.needs_confirmation and request.tool_execution:
                    call = request.tool_execution
                    print("Tool:", call.tool_name, call.tool_args)
                    if input("Allow this call? [y/N] ").strip().lower() in {"y", "yes"}:
                        request.confirm()
                    else:
                        request.reject(note="Reviewer declined.")
                decisions.append(request)
            active.executor_requirements = decisions
            result = workflow.continue_run(result)
        if result.is_paused:
            raise RuntimeError("Another review was requested. Stopping here.")
        result.raise_for_status()
        print(result.content)
