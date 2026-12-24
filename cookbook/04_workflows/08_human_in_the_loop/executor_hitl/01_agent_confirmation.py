"""Ask before an agent uses a sample weather tool inside a workflow step."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.requirement import RunRequirement
from agno.tools import tool
from agno.workflow import Step, Workflow


@tool(requires_confirmation=True)
def get_weather(city: str) -> str:
    """Look up sample weather for a city."""
    print("Checking sample weather for", city)
    return f"{city}: light rain."


def review_tools(step):
    decisions = []
    for item in step.executor_requirements or []:
        request = RunRequirement.from_dict(item) if isinstance(item, dict) else item
        if request.needs_confirmation and request.tool_execution:
            call = request.tool_execution
            print("Tool:", call.tool_name, call.tool_args)
            if input("Allow this call? [y/N] ").strip().lower() in {"y", "yes"}:
                request.confirm()
            else:
                request.reject(note="Reviewer declined.")
        decisions.append(request)
    step.executor_requirements = decisions


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[get_weather],
            instructions="""\
Use get_weather for the sample forecast.
If the reviewer declines, say the forecast was not checked.
""",
        )
        workflow = Workflow(
            name="Forecast",
            db=db,
            steps=[Step(name="Check weather", agent=agent, max_retries=0)],
        )
        result = workflow.run("What is the sample weather in Tokyo?")
        while result.is_paused:
            for step in result.step_requirements or []:
                if step.needs_executor_resolution:
                    review_tools(step)
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
