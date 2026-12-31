"""Choose a support desk from the output of a named classifier."""

from agno.workflow import CEL_AVAILABLE, Router, Step, StepInput, StepOutput, Workflow


def classify(step_input: StepInput) -> StepOutput:
    ticket = str(step_input.input)
    if "invoice" in ticket:
        return StepOutput(content="BILLING")
    if "API" in ticket:
        return StepOutput(content="TECHNICAL")
    return StepOutput(content="GENERAL")


def billing(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Ask for the invoice number.")


def technical(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Ask for a request ID.")


def general(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Check the support FAQ.")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Previous Step Outputs Router",
        steps=[
            Step(name="Classify", executor=classify),
            Router(
                name="Support desk",
                selector=(
                    'previous_step_outputs.Classify.contains("BILLING") ? "Billing" : '
                    'previous_step_outputs.Classify.contains("TECHNICAL") ? "Technical" : "General"'
                ),
                choices=[
                    Step(name="Billing", executor=billing),
                    Step(name="Technical", executor=technical),
                    Step(name="General", executor=general),
                ],
            ),
        ],
    )
    for ticket in ("Duplicate invoice", "API unavailable", "Where is the manual?"):
        print(ticket)
        result = workflow.run(ticket)
        result.raise_for_status()
        print(result.content)
