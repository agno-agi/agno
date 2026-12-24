"""Give a saved writing session a generated name, then choose a custom one."""

from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, StepInput, StepOutput, Workflow


def make_outline(step_input: StepInput) -> StepOutput:
    topic = step_input.input
    return StepOutput(content=f"Why {topic}?\nHow it works\nWhere to start")


if __name__ == "__main__":
    workflow = Workflow(
        name="Article planning",
        description="Draft outline",
        db=InMemoryDb(),
        session_id="article-42",
        steps=[Step(name="Outline", executor=make_outline)],
    )

    # Create the session before trying to rename it.
    print(workflow.run("solar power").content)
    workflow.set_session_name(autogenerate=True)
    print("Generated:", workflow.get_session_name())

    workflow.set_session_name(session_name="A renter's guide to solar power")
    print("Custom:", workflow.get_session_name())
