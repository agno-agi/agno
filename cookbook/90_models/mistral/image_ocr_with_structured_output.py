"""Extract a typed list of charges from a receipt."""

from pathlib import Path
from typing import Optional

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel


class LineItem(BaseModel):
    name: str
    price: float


class Receipt(BaseModel):
    bill_number: Optional[str] = None
    items: list[LineItem]
    total_price: float


if __name__ == "__main__":
    from agno.models.mistral.mistral import MistralChat

    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=MistralChat(id="ministral-14b-2512"), output_schema=Receipt)

    result = agent.run(
        "Extract the line items, total and bill number if present. Use the printed line totals for prices.",
        images=[Image(filepath=image_path)],
    )
    result.raise_for_status()
    if not isinstance(result.content, Receipt):
        raise ValueError("Expected receipt line items and a total.")
    print(result.content.model_dump_json(indent=2))
