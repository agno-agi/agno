"""Use a workflow router to generate an image or write a video storyboard."""

import argparse
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.tools.openai import OpenAITools
from agno.workflow import Router, Step, StepInput, StepOutput, Steps, Workflow
from agno.workflow.router import WorkflowSteps


def save_image(step_input: StepInput) -> StepOutput:
    if not step_input.images or not step_input.images[0].content:
        return StepOutput(success=False, error="The image tool returned no image.")
    with NamedTemporaryFile(suffix=".png", delete=False) as output:
        output.write(step_input.images[0].content)
    return StepOutput(content=f"Image saved to {output.name}")


def build_workflow() -> Workflow:
    illustrator = Agent(
        name="Illustrator",
        model="openai:gpt-6.1-terra",
        instructions="""Call generate_image once.
Use the supplied scene and keep the requested style and composition.""",
        tools=[
            OpenAITools(
                enable_transcription=False,
                enable_speech_generation=False,
                stop_after_tool_call_tools=["generate_image"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
    )
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        instructions="""Draft a storyboard for a 15-second video.
Describe three shots with camera movement and a duration for each.""",
    )
    editor = Agent(
        name="Editor",
        model="openai:gpt-6.1-terra",
        instructions="""Revise the storyboard so the three shots flow together.
Return the three shots with time ranges covering exactly 15 seconds.""",
    )

    image = Steps(
        name="Illustration",
        steps=[
            Step(name="Illustrate", agent=illustrator),
            Step(name="Save", executor=save_image),
        ],
    )
    video = Steps(
        name="Storyboard",
        steps=[Step(name="Draft", agent=writer), Step(name="Revise", agent=editor)],
    )

    def select_media(request: StepInput) -> WorkflowSteps:
        if str(request.input).startswith("Image:"):
            return [image]
        if str(request.input).startswith("Video:"):
            return [video]
        raise ValueError("Start the request with Image: or Video:")

    return Workflow(
        name="Forest scenes",
        steps=[
            Router(name="Choose format", selector=select_media, choices=[image, video])
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "format", choices=["image", "video"], nargs="?", default="video"
    )
    args = parser.parse_args()

    scene = "Fireflies light a path through a forest of blue mushrooms."
    result = build_workflow().run(f"{args.format.title()}: {scene}")
    result.raise_for_status()
    print("Video storyboard" if args.format == "video" else "Illustration")
    print(result.content)
