"""Compare two priority values using a CEL condition without a model call."""

from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def expedite(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Priority queue: {step_input.input}")


def queue(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Standard queue: {step_input.input}")


if __name__ == "__main__":
    workflow = Workflow(
        name="Priority Routing",
        steps=[
            Condition(
                name="Priority Gate",
                evaluator="additional_data.priority > 5",
                steps=[Step(name="High Priority", executor=expedite)],
                else_steps=[Step(name="Low Priority", executor=queue)],
            )
        ],
    )
    for priority in (5, 6):
        result = workflow.run(
            "Review this report.", additional_data={"priority": priority}
        )
        result.raise_for_status()
        print(priority, result.content)
