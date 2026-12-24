"""Read a receipt with a vision deployment on Foundry's OpenAI-compatible API."""

from os import environ
from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.media import Image
    from agno.models.openai.like import OpenAILike

    cookbook = Path(__file__).resolve().parents[3]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(
        model=OpenAILike(
            id=environ["FOUNDRY_DEPLOYMENT"],
            api_key=environ["FOUNDRY_API_KEY"],
            base_url=environ["FOUNDRY_BASE_URL"],
        ),
    )
    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[Image(filepath=image_path, detail="high")],
    )
