"""Read a restaurant receipt from image bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.cohere.chat import Cohere

    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=Cohere(id="command-a-vision-07-2025"))

    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[
            Image(
                content=image_path.read_bytes(), format="jpeg", mime_type="image/jpeg"
            )
        ],
        stream=True,
    )
