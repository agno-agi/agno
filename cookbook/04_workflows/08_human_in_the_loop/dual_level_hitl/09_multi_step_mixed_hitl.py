"""Collect a project brief, confirm planning tools and review the final plan."""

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
def draft_plan(project: str) -> str:
    """Prepare two sample planning tasks for a fictional project."""
    print(f"Planning {project}")
    return f"For {project}, interview a user and test a prototype."


@tool(requires_confirmation=True)
def preview_plan(plan: str) -> str:
    """Display a plan for review without publishing it."""
    print(f"Plan preview: {plan}")
    return plan


def gather(step_input: StepInput) -> StepOutput:
    brief = (step_input.additional_data or {})["user_input"]
    return StepOutput(content=f"{brief['project']}: {brief['scope']}")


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
        planner = Agent(
            name="Planner",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[draft_plan],
            instructions="""\
Call draft_plan once. Pass the project name from the brief. Adapt the tasks to its scope.
If the reviewer declines, report that and stop without trying again.
""",
        )

        editor = Agent(
            name="Editor",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[preview_plan],
            instructions="""\
Call preview_plan once. Use the previous step’s plan. Apply any requested edits before previewing it.
If the reviewer declines, report that and stop without trying again.
""",
        )

        workflow = Workflow(
            name="Project review",
            db=db,
            steps=[
                Step(
                    name="Gather",
                    executor=gather,
                    human_review=HumanReview(
                        requires_user_input=True,
                        user_input_schema=[
                            {"name": "project", "field_type": "str", "required": True},
                            {"name": "scope", "field_type": "str", "required": True},
                        ],
                    ),
                ),
                Step(
                    name="Plan",
                    agent=planner,
                    max_retries=0,
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Generate a project plan?",
                        on_reject=OnReject.cancel,
                    ),
                ),
                Step(
                    name="Review",
                    agent=editor,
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
            "Prepare a plan for the supplied project.", stream=True, stream_events=True
        )
        result = read_stream(workflow, events)

        revisions = 0
        # Allow three initial decisions, then up to three tool and review pairs.
        for _ in range(9):
            if not result.is_paused:
                break
            if not result.step_requirements:
                raise RuntimeError("Missing review requirement.")
            active = result.step_requirements[-1]
            if active.needs_executor_resolution:
                review_tools(active)
            elif active.needs_user_input:
                project = input("Fictional project name (blank to stop): ").strip()
                if not project:
                    raise SystemExit("Plan cancelled.")
                scope = input("Short project scope: ").strip()
                if not scope:
                    raise SystemExit("Provide a project scope.")
                active.set_user_input(project=project, scope=scope)
            elif active.needs_confirmation:
                print(active.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    active.confirm()
                else:
                    active.reject()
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
