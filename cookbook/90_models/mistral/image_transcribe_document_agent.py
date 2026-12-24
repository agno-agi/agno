"""Transcribe a receipt while preserving its layout."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.mistral.mistral import MistralChat

    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=MistralChat(id="ministral-14b-2512"))

    agent.print_response(
        "Transcribe this receipt line by line. Use [unclear] for any text you cannot read.",
        images=[Image(filepath=image_path)],
    )
