"""Select a message format by passing a route in additional_data."""

from agno.workflow import CEL_AVAILABLE, Router, Step, StepInput, StepOutput, Workflow


def email(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Hello everyone, {step_input.input}")


def blog(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Release notes: {step_input.input}")


def short_post(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Update: {step_input.input}")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Additional Data Router",
        steps=[
            Router(
                name="Choose format",
                selector="additional_data.route",
                choices=[
                    Step(name="Email", executor=email),
                    Step(name="Blog", executor=blog),
                    Step(name="Short post", executor=short_post),
                ],
            ),
        ],
    )
    for route in ("Email", "Blog", "Short post"):
        print(route)
        result = workflow.run(
            "Exports now support CSV.", additional_data={"route": route}
        )
        result.raise_for_status()
        print(result.content)
