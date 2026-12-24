"""Read a restaurant receipt from image bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    from agno.models.meta import LlamaOpenAI

    cookbook = Path(__file__).resolve().parents[3]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=LlamaOpenAI(id="Llama-4-Maverick-17B-128E-Instruct-FP8"))

    agent.print_response(
        "List the items and prices on this receipt. What total did the customer pay?",
        images=[
            Image(
                content=image_path.read_bytes(), format="jpeg", mime_type="image/jpeg"
            )
        ],
        stream=True,
    )
