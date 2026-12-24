"""Read a restaurant receipt from image bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.anthropic.claude import Claude

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "07_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=Claude(id="claude-sonnet-4-20250514"))

    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[
            Image(
                content=image_path.read_bytes(), format="jpeg", mime_type="image/jpeg"
            )
        ],
        stream=True,
    )
