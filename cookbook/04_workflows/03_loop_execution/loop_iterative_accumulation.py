"""Add ten on each pass until a score reaches fifty."""

from agno.workflow import Loop, Step, StepInput, StepOutput, Workflow


def add_ten(step_input: StepInput) -> StepOutput:
    previous = step_input.get_last_step_content()
    score = int(previous if previous is not None else step_input.input)
    print(f"{score} + 10 = {score + 10}")
    return StepOutput(content=str(score + 10))


workflow = Workflow(
    name="Build up a score",
    steps=[
        Loop(
            name="Reach fifty",
            steps=[Step(name="Add ten", executor=add_ten)],
            forward_iteration_output=True,
            end_condition=lambda outputs: int(outputs[-1].content) >= 50,
            max_iterations=10,
        )
    ],
)

if __name__ == "__main__":
    workflow.print_response("35")
