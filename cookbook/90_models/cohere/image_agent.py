"""Identify a landmark from an image URL."""

from agno.agent import Agent
from agno.media import Image
from agno.models.cohere import Cohere

if __name__ == "__main__":
    agent = Agent(model=Cohere(id="c4ai-aya-vision-8b"))

    agent.print_response(
        "Which bridge is this? Point out two visible clues that support your answer.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
        stream=True,
    )
