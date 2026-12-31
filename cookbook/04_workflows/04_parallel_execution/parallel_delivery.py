"""Compare two delivery quotes from a parallel step before picking a carrier."""

from agno.workflow import Parallel, Step, StepInput, StepOutput, Workflow


def local_quote(step_input: StepInput) -> StepOutput:
    kg = int(str(step_input.input))
    return StepOutput(content=str(3 + 2 * kg))


def express_quote(step_input: StepInput) -> StepOutput:
    kg = int(str(step_input.input))
    return StepOutput(content=str(7 + kg))


def choose_carrier(step_input: StepInput) -> StepOutput:
    quotes = step_input.get_step_content("Quotes")
    if not isinstance(quotes, dict) or len(quotes) != 2:
        raise ValueError("Both delivery quotes are required.")
    costs = {name: int(value) for name, value in quotes.items()}
    carrier = min(costs, key=costs.__getitem__)
    return StepOutput(
        content=f"{carrier} costs ${costs[carrier]} for {step_input.input} kg."
    )


workflow = Workflow(
    name="Delivery quotes",
    steps=[
        # Parallel takes separate branches. Its annotation currently expects lists.
        Parallel(
            Step(name="Local", executor=local_quote),  # type: ignore[arg-type]
            Step(name="Express", executor=express_quote),  # type: ignore[arg-type]
            name="Quotes",
        ),
        Step(name="Choose carrier", executor=choose_carrier),
    ],
)


if __name__ == "__main__":
    for weight in ("2", "6"):
        result = workflow.run(weight)
        result.raise_for_status()
        print(result.content)
