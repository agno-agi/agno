"""Pick a notification channel, then inspect the message before previewing it."""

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
    Router,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def email(step_input: StepInput) -> StepOutput:
    print("Selected email.")
    return StepOutput(content=f"Prepare a email preview. {step_input.input}")


def sms(step_input: StepInput) -> StepOutput:
    print("Selected sms.")
    return StepOutput(content=f"Prepare a sms preview. {step_input.input}")


def slack(step_input: StepInput) -> StepOutput:
    print("Selected slack.")
    return StepOutput(content=f"Prepare a slack preview. {step_input.input}")


@tool(requires_confirmation=True)
def preview_notification(message: str) -> str:
    """Preview the notification locally."""
    print(f"Notification preview: {message}")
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
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[preview_notification],
            instructions="""\
Call preview_notification once. Include the selected option from the previous step in your message.
If the reviewer declines, report that and stop without trying again.
""",
        )

        workflow = Workflow(
            name="Notification review",
            db=db,
            steps=[
                Router(
                    name="Channel",
                    choices=[
                        Step(name="email", executor=email),
                        Step(name="sms", executor=sms),
                        Step(name="slack", executor=slack),
                    ],
                    human_review=HumanReview(
                        requires_user_input=True,
                        user_input_message="Choose a notification channel.",
                    ),
                ),
                Step(name="Preview", agent=reviewer, max_retries=0),
            ],
        )
        events = workflow.run(
            "Announce the new export feature to the team.",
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
            elif active.needs_route_selection:
                print(active.user_input_message, active.available_choices)
                channel = input("Channel (blank to stop): ").strip().lower()
                if not channel:
                    raise SystemExit("Notification cancelled.")
                if channel not in (active.available_choices or []):
                    raise SystemExit("Choose email, sms or slack.")
                active.select(channel)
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
