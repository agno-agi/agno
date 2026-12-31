"""Adapt a copy of an editorial workflow without changing the original."""

from agno.run import RunContext
from agno.workflow import Step, StepInput, StepOutput, Workflow


def brief(step_input: StepInput, run_context: RunContext) -> StepOutput:
    audience = run_context.session_state["audience"]
    return StepOutput(content=f"Explain {step_input.input} to {audience}.")


if __name__ == "__main__":
    original = Workflow(
        name="Engineering newsletter",
        session_id="engineering",
        session_state={"audience": "developers"},
        metadata={"owner": "engineering"},
        steps=[Step(name="Technical brief", executor=brief)],
    )

    copy = original.deep_copy(
        update={"name": "Company newsletter", "session_id": "company"}
    )
    copy.session_state["audience"] = "all employees"
    copy.metadata["owner"] = "communications"
    copy.steps[0].name = "Company brief"

    for workflow in [original, copy]:
        print(workflow.name, workflow.session_id, workflow.metadata)
        print(workflow.steps[0].name, workflow.run("the new dashboard").content)
