"""Pass request metadata alongside the message and compare the defaults."""

from agno.workflow import Step, StepInput, StepOutput, Workflow


def format_request(step_input: StepInput) -> StepOutput:
    metadata = step_input.additional_data or {}
    customer = metadata.get("customer_id", "unknown")
    priority = metadata.get("priority", "normal")
    return StepOutput(
        content=f"{priority.upper()} request for {customer}: {step_input.input}"
    )


workflow = Workflow(
    name="Support requests",
    steps=[Step(name="Label request", executor=format_request)],
)


if __name__ == "__main__":
    for details in ({"customer_id": "cust_123", "priority": "high"}, {}):
        result = workflow.run("Reset account access", additional_data=details)
        result.raise_for_status()
        print(result.content)
