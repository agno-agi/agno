"""Extract line items and the total from a restaurant receipt."""

from os import environ
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.azure import AzureAIFoundry

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=AzureAIFoundry(id=environ["AZURE_FOUNDRY_DEPLOYMENT"]))

    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[Image(filepath=image_path, detail="high")],
        stream=True,
    )
