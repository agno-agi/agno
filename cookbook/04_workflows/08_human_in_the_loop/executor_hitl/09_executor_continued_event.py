"""Watch StepExecutorContinued identify the executor resuming a weather lookup."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent
from agno.run.requirement import RunRequirement
from agno.run.workflow import (
    StepErrorEvent,
    StepExecutorContinuedEvent,
    WorkflowErrorEvent,
)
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


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
        if isinstance(event, StepExecutorContinuedEvent):
            print(event.event, event.step_name, event.executor_name)
        else:
            print(event.event)
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        run_id, session_id = event.run_id, event.session_id
    result = workflow.get_run_output(run_id, session_id=session_id) if run_id else None
    if not result:
        raise RuntimeError("Could not load the streamed run.")
    return result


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

        workflow = Workflow(
            name="Weather review",
            db=db,
            steps=[
                Step(name="Weather", agent=agent, max_retries=0),
                Step(name="Report", executor=report),
            ],
        )
        events = workflow.run(
            "What is the sample weather in Tokyo?", stream=True, stream_events=True
        )
        result = read_stream(workflow, events)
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
            events = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, events)
        if result.is_paused:
            raise RuntimeError("Another review was requested. Stopping here.")
        result.raise_for_status()
        print(result.content)
