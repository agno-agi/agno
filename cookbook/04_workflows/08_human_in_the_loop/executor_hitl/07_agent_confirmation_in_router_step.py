"""Resume a routed analysis after approving the selected agent’s tool."""

from argparse import ArgumentParser
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent
from agno.run.requirement import RunRequirement
from agno.run.workflow import (
    StepErrorEvent,
    WorkflowErrorEvent,
)
from agno.tools import tool
from agno.workflow import (
    Router,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)
from agno.workflow.router import WorkflowSteps


@tool(requires_confirmation=True)
def order_breakdown(region: str) -> str:
    """Read a fictional regional order breakdown."""
    print("Reading the sample for", region)
    return f"{region}: 12 online and 5 in-store orders."


def quick(step_input: StepInput) -> StepOutput:
    return StepOutput(content="17 orders in total.")


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Summary: {step_input.previous_step_content}")


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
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
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Choose the local summary without a model call.",
    )
    args = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        agent = Agent(
            name="Orders",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[order_breakdown],
            instructions="""\
Call order_breakdown once for the supplied region.
If the reviewer declines, stop without trying again.
""",
        )

        summary = Step(name="Quick", executor=quick)
        detailed = Step(name="Detailed", agent=agent, max_retries=0)

        def select_report(step_input: StepInput) -> WorkflowSteps:
            return [summary] if step_input.input == "summary" else [detailed]

        workflow = Workflow(
            name="Orders review",
            db=db,
            steps=[
                Router(
                    name="Analysis",
                    selector=select_report,
                    choices=[summary, detailed],
                ),
                Step(name="Report", executor=report),
            ],
        )
        events = workflow.run(
            "summary" if args.quick else "north", stream=True, stream_events=True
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
