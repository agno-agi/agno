"""Investigate a fictional supplier with two independent checks and a risk review."""

from agno.workflow import Parallel, Step, Workflow
from agno.workflow.types import StepInput, StepOutput

QUESTION = "What should we investigate before expanding the Alder Components pilot?"


def market(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Question: {step_input.input}\nAlder supplies a single product. Demand is seasonal."
    )


def fundamentals(step_input: StepInput) -> StepOutput:
    revenue, costs = 120_000, 84_000
    margin = (revenue - costs) / revenue
    return StepOutput(content=f"Last quarter's gross margin was {margin:.0%}.")


def deliveries(step_input: StepInput) -> StepOutput:
    on_time, total = 42, 50
    return StepOutput(
        content=f"{on_time} of {total} orders arrived on time ({on_time / total:.0%})."
    )


def assess_risk(step_input: StepInput) -> StepOutput:
    findings = step_input.get_step_content("Investigation")
    if not isinstance(findings, dict) or not all(
        findings.get(key) for key in ("Margins", "Delivery")
    ):
        raise ValueError("The review needs both margin and delivery evidence.")
    return StepOutput(
        content=(
            f"{step_input.get_step_content('Market')}\n"
            f"Margins: {findings['Margins']}\n"
            f"Delivery: {findings['Delivery']}\n"
            "Risk: One quarter may hide peak-season delays. Request monthly delivery data."
        )
    )


def build_review() -> Workflow:
    return Workflow(
        id="alder-review",
        name="Alder supplier review",
        steps=[
            Step(name="Market", executor=market),
            Parallel(
                Step(name="Margins", executor=fundamentals),  # type: ignore[arg-type]
                Step(name="Delivery", executor=deliveries),  # type: ignore[arg-type]
                name="Investigation",
            ),
            Step(name="Risk", executor=assess_risk),
        ],
    )


if __name__ == "__main__":
    result = build_review().run(QUESTION)
    result.raise_for_status()
    print(result.content)
