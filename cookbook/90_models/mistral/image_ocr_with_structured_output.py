"""Extract a typed list of charges from a receipt."""

from pathlib import Path
from typing import Optional

from agno.agent import Agent
from agno.media import Image
from agno.models.mistral.mistral import MistralChat
from pydantic import BaseModel


class LineItem(BaseModel):
    name: str
    price: float


class Receipt(BaseModel):
    bill_number: Optional[str] = None
    items: list[LineItem]
    total_price: float


if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[2]
    image_path = cookbook / "11_knowledge/testing_resources/restaurant_invoice.jpeg"

    agent = Agent(model=MistralChat(id="pixtral-12b-2409"), output_schema=Receipt)

    agent.print_response(
        "Extract the line items, total and bill number if present. Use the printed line totals for prices.",
        images=[Image(filepath=image_path)],
    )
