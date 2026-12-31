"""Run an extra documentation review when a release declares a breaking change."""

from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def needs_review(step_input: StepInput) -> bool:
    return (
        isinstance(step_input.input, dict) and step_input.input.get("breaking") is True
    )


def migration_review(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Ask the editor to check the migration instructions.")


def standard_review(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Use the standard checklist.")


if __name__ == "__main__":
    workflow = Workflow(
        name="Release review",
        steps=[
            Condition(
                name="Breaking change",
                evaluator=needs_review,
                steps=[Step(name="Migration", executor=migration_review)],
                else_steps=[Step(name="Standard", executor=standard_review)],
            )
        ],
    )
    for release in ({"breaking": True}, {"breaking": False}, {}, {"breaking": "true"}):
        result = workflow.run(release)
        result.raise_for_status()
        print(release, result.content)
