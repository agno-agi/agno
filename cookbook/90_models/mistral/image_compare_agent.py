"""Compare two workflow diagrams in one prompt."""

from base64 import b64encode
from pathlib import Path

from agno.agent import Agent
from agno.media import Image


def png_image(path: Path) -> Image:
    # A data URL preserves the PNG MIME type when the adapter defaults to JPEG.
    encoded = b64encode(path.read_bytes()).decode("ascii")
    return Image(url=f"data:image/png;base64,{encoded}")


if __name__ == "__main__":
    from agno.models.mistral import MistralChat

    cookbook = Path(__file__).resolve().parents[2]
    diagrams = cookbook / "04_workflows/assets"

    agent = Agent(model=MistralChat(id="ministral-14b-2512"))

    agent.print_response(
        "Compare these diagrams. Which workflow repeats a step, and which runs steps in parallel?",
        images=[
            png_image(diagrams / "loop_steps.png"),
            png_image(diagrams / "parallel_steps.png"),
        ],
        stream=True,
    )
