"""Use a session_state preference to switch between brief and detailed reports."""

from agno.workflow import CEL_AVAILABLE, Router, Step, StepInput, StepOutput, Workflow


def brief(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Three orders were late.")


def detailed(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content="Three of 40 orders were late. Two delays occurred on Friday."
    )


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Session State Router",
        steps=[
            Router(
                name="Report style",
                selector="session_state.preferred_handler",
                choices=[
                    Step(name="Brief", executor=brief),
                    Step(name="Detailed", executor=detailed),
                ],
            ),
        ],
    )
    for style in ("Brief", "Detailed"):
        print(style)
        result = workflow.run(
            "Summarize deliveries.", session_state={"preferred_handler": style}
        )
        result.raise_for_status()
        print(result.content)
