"""Extract line items and the total from a restaurant receipt."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.aws import Claude

    cookbook = Path(__file__).resolve().parents[3]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=Claude(id="global.anthropic.claude-sonnet-4-5-20250929-v1:0"))

    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[Image(filepath=image_path)],
        stream=True,
    )
