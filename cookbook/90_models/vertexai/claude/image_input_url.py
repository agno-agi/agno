"""Identify a landmark from an image URL."""

from agno.agent import Agent
from agno.media import Image
from agno.models.vertexai.claude import Claude

if __name__ == "__main__":
    agent = Agent(model=Claude(id="claude-sonnet-4@20250514"))

    agent.print_response(
        "Which bridge is this? Point out two visible clues that support your answer.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
        stream=True,
    )
