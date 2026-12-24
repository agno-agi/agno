"""Compare two workflow diagrams in one prompt."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.mistral.mistral import MistralChat

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    diagrams = cookbook / "04_workflows/assets"

    agent = Agent(model=MistralChat(id="pixtral-12b-2409"))

    agent.print_response(
        "Compare these diagrams. Which workflow repeats a step, and which runs steps in parallel?",
        images=[
            Image(filepath=diagrams / "loop_steps.png"),
            Image(filepath=diagrams / "parallel_steps.png"),
        ],
        stream=True,
    )
