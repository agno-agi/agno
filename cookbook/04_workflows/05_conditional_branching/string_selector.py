"""Route support tickets by returning the exact name of a step."""

from agno.workflow import Router, Step, StepInput, StepOutput, Workflow


def choose_desk(step_input: StepInput) -> str:
    ticket = str(step_input.input).lower()
    if "invoice" in ticket or "refund" in ticket:
        return "Billing"
    if "login" in ticket or "password" in ticket:
        return "Account access"
    return "General support"


def billing(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Billing needs your invoice number.")


def access(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Account access can send you a reset link.")


def general(step_input: StepInput) -> StepOutput:
    return StepOutput(content="General support will review your question.")


workflow = Workflow(
    name="Support desk",
    steps=[
        Router(
            name="Choose a desk",
            selector=choose_desk,
            choices=[
                Step(name="Billing", executor=billing),
                Step(name="Account access", executor=access),
                Step(name="General support", executor=general),
            ],
        )
    ],
)

if __name__ == "__main__":
    for ticket in (
        "I lost my invoice.",
        "I forgot my password.",
        "Can I change plans?",
    ):
        result = workflow.run(ticket)
        result.raise_for_status()
        print(ticket, result.content)
