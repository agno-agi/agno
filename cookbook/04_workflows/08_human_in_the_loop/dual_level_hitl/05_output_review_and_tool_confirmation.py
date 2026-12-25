"""Review a sample data lookup, then approve, edit or revise the report."""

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
    OnReject,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


@tool(requires_confirmation=True)
def read_activity(day: str) -> str:
    """Read a fictional activity count for a weekday."""
    print(f"Sample activity for {day}")
    return f"{day}: 42 active users out of 60."


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Reviewed text: {step_input.previous_step_content}")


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
        analyst = Agent(
            name="Analyst",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[read_activity],
            instructions="""\
Call read_activity once. Summarize the result and apply any requested edits.
If the reviewer declines, report that and stop without trying again.
""",
        )

        workflow = Workflow(
            name="Report review",
            db=db,
            steps=[
                Step(
                    name="Analyze",
                    agent=analyst,
                    max_retries=0,
                    human_review=HumanReview(
                        requires_output_review=True,
                        on_reject=OnReject.retry,
                        max_retries=2,
                    ),
                ),
                Step(name="Report", executor=report),
            ],
        )
        events = workflow.run(
            "Summarize Monday's active users.", stream=True, stream_events=True
        )
        result = read_stream(workflow, events)

        revisions = 0
        # Allow three drafts, each with a tool decision and an output review.
        for _ in range(6):
            if not result.is_paused:
                break
            if not result.step_requirements:
                raise RuntimeError("Missing review requirement.")
            active = result.step_requirements[-1]
            if active.needs_executor_resolution:
                review_tools(active)
            elif active.needs_output_review:
                if not active.step_output:
                    raise RuntimeError("Missing draft.")
                print("Draft:", active.step_output.content)
                decision = (
                    input("Approve, edit or retry? [a/e/r, blank to stop] ")
                    .strip()
                    .lower()
                )
                if decision == "a":
                    active.confirm()
                elif decision == "e":
                    edited = input("Replacement text: ").strip()
                    if not edited:
                        raise SystemExit("No changes submitted.")
                    active.edit(edited)
                elif decision == "r":
                    if revisions >= 2:
                        raise SystemExit("No more revisions. Draft discarded.")
                    revisions += 1
                    active.reject(feedback=input("What should change? ").strip())
                else:
                    raise SystemExit("Draft discarded.")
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
