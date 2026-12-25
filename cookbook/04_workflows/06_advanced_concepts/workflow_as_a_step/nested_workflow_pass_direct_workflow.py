"""Pass a workflow directly as a step and see which name Agno gives it."""

from agno.workflow import StepInput, StepOutput, Workflow


def count_votes(step_input: StepInput) -> StepOutput:
    votes = str(step_input.input).split()
    return StepOutput(content=f"{votes.count('Friday')} of {len(votes)} chose Friday.")


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Workshop poll: {step_input.previous_step_content}")


poll = Workflow(name="Count votes", steps=[count_votes])
# Agno wraps poll in a step named after the workflow.
newsletter = Workflow(name="Newsletter", steps=[poll, report])


if __name__ == "__main__":
    result = newsletter.run("Friday Monday Friday Friday")
    result.raise_for_status()
    for step in result.step_results or []:
        if isinstance(step, StepOutput):
            print(step.step_name, step.content)
