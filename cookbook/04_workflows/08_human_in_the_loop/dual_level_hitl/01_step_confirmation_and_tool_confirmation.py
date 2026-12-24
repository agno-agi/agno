"""Review a step and its proposed alert separately. Only print a local preview."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.requirement import RunRequirement
from agno.tools import tool
from agno.workflow import HumanReview, OnReject, Step, Workflow


@tool(requires_confirmation=True)
def preview_alert(city: str, message: str) -> str:
    """Display a local alert preview without sending it."""
    print(f"Preview for {city}: {message}")
    return "Preview ready."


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
            tools=[preview_alert],
            instructions="""\
Use preview_alert to display the requested local preview once.
If the reviewer declines, stop without trying again.
""",
        )
        preview = Step(
            name="Prepare preview",
            agent=agent,
            max_retries=0,
            human_review=HumanReview(
                requires_confirmation=True,
                confirmation_message="Ask the agent to prepare a rain alert for Tokyo?",
                on_reject=OnReject.cancel,
            ),
        )
        workflow = Workflow(name="Review alert", db=db, steps=[preview])
        result = workflow.run("Prepare a sample rain alert for Tokyo.")
        while result.is_paused:
            # A second pause can still carry the earlier step decision.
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
            result = workflow.continue_run(result)

        if result.is_cancelled:
            print("Preview cancelled.")
        else:
            result.raise_for_status()
            print(result.content)
