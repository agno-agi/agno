"""Identify a landmark from an image URL."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.media import Image
    from agno.models.anthropic import Claude

    agent = Agent(model=Claude(id="claude-sonnet-4-6"))

    agent.print_response(
        "Which bridge is this? Point out two visible clues that support your answer.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
        stream=True,
    )
