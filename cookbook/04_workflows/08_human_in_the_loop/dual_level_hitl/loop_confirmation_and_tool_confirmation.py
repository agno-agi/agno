"""Approve a writing loop before reviewing its draft preview tool."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent
from agno.run.requirement import RunRequirement
from agno.run.workflow import StepErrorEvent, WorkflowErrorEvent
from agno.tools import tool
from agno.workflow import (
    HumanReview,
    Loop,
    OnReject,
    Step,
    Workflow,
)


@tool(requires_confirmation=True)
def preview_post(draft: str) -> str:
    """Preview one sentence for the local bulletin."""
    print(f"Post preview: {draft}")
    return draft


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
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[preview_post],
            instructions="""\
Call preview_post once. Keep the summary short.
If the reviewer declines, report that and stop without trying again.
""",
        )

        workflow = Workflow(
            name="Draft review",
            db=db,
            steps=[
                Loop(
                    name="Writing pass",
                    max_iterations=1,
                    steps=[Step(name="Draft", agent=writer, max_retries=0)],
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Start a single writing pass?",
                        on_reject=OnReject.cancel,
                    ),
                )
            ],
        )
        events = workflow.run(
            "Write one sentence about a neighborhood book exchange.",
            stream=True,
            stream_events=True,
        )
        result = read_stream(workflow, events)

        # Handle one workflow decision and one tool review.
        for _ in range(2):
            if not result.is_paused:
                break
            if not result.step_requirements:
                raise RuntimeError("Missing review requirement.")
            active = result.step_requirements[-1]
            if active.needs_executor_resolution:
                review_tools(active)
            elif active.needs_confirmation:
                print(active.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    active.confirm()
                else:
                    active.reject()
            else:
                raise RuntimeError("Unexpected review requirement.")
            events = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, events)

        if result.is_paused:
            raise RuntimeError("Review limit reached. Stopping here.")
        if result.is_cancelled:
            print("Workflow cancelled.")
        else:
            result.raise_for_status()
            print(result.content)
