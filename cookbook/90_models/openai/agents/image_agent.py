"""Identify a landmark from a public image URL."""

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra")
    reply = agent.run(
        "Identify the landmark and point out two visible clues.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
    )
    reply.raise_for_status()
    print(reply.content)
