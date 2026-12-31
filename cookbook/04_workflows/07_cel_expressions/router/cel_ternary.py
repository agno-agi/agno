"""Choose video or image instructions with a CEL ternary expression."""

from agno.workflow import CEL_AVAILABLE, Router, Step, StepInput, StepOutput, Workflow


def video(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Check the video duration and captions.")


def image(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Check the image dimensions and alt text.")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Ternary Router",
        steps=[
            Router(
                name="Media checklist",
                selector='input.contains("video") ? "Video" : "Image"',
                choices=[
                    Step(name="Video", executor=video),
                    Step(name="Image", executor=image),
                ],
            ),
        ],
    )
    for request in ("Prepare a video", "Prepare an image"):
        print(request)
        result = workflow.run(request)
        result.raise_for_status()
        print(result.content)
