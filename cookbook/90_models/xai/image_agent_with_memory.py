"""Ask a follow-up question without attaching the receipt again."""

from pathlib import Path

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Image
from agno.models.xai import xAI

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(
        model=xAI(id="grok-2-vision-latest"),
        num_history_runs=3,
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[Image(filepath=image_path)],
    )
    agent.print_response(
        "Divide that total equally among three people. Show the calculation."
    )
