"""Identify a landmark from an image URL."""

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.cohere import Cohere

    agent = Agent(model=Cohere(id="command-a-vision-07-2025"))

    agent.print_response(
        "Which bridge is this? Point out two visible clues that support your answer.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
        stream=True,
    )
