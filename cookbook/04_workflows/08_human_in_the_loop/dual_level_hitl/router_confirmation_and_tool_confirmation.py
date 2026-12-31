"""Confirm a router before its selector runs, then review the selected preview tool."""

from argparse import ArgumentParser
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
    Router,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)
from agno.workflow.router import WorkflowSteps


def restart(step_input: StepInput) -> StepOutput:
    print("Selected restart.")
    return StepOutput(content=f"Prepare a restart preview. {step_input.input}")


def scale(step_input: StepInput) -> StepOutput:
    print("Selected scale.")
    return StepOutput(content=f"Prepare a scale preview. {step_input.input}")


@tool(requires_confirmation=True)
def preview_action(message: str) -> str:
    """Preview the action locally."""
    print(f"Action preview: {message}")
    return message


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
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("restart", "scale"), default="restart")
    action = parser.parse_args().action
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[preview_action],
            instructions="""\
Call preview_action once. Include the selected option from the previous step in your message.
If the reviewer declines, report that and stop without trying again.
""",
        )

        restart_step = Step(name="Restart", executor=restart)
        scale_step = Step(name="Scale", executor=scale)

        def select_action(step_input: StepInput) -> WorkflowSteps:
            if "restart" in str(step_input.input):
                return [restart_step]
            return [scale_step]

        workflow = Workflow(
            name="Service review",
            db=db,
            steps=[
                Router(
                    name="Service action",
                    selector=select_action,
                    choices=[restart_step, scale_step],
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message=f"Prepare a {action} preview?",
                        on_reject=OnReject.cancel,
                    ),
                ),
                Step(name="Preview", agent=reviewer, max_retries=0),
            ],
        )
        events = workflow.run(
            f"Preview {action} for auth-service.", stream=True, stream_events=True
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
