"""Preview a pickup or delivery order using a nested Pydantic tool input."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.anthropic import Claude
from pydantic import BaseModel, Field


class Item(BaseModel):
    name: str
    quantity: int = Field(gt=0)
    unit_price_cents: int = Field(ge=0)


class Pickup(BaseModel):
    store: str


class Delivery(BaseModel):
    street: str
    city: str
    instructions: str | None = None


class Order(BaseModel):
    items: list[Item] = Field(min_length=1)
    fulfillment: Pickup | Delivery


def preview_order(order: Order) -> str:
    """Calculate a draft total without placing an order or taking payment."""
    total = sum(item.quantity * item.unit_price_cents for item in order.items)
    method = "pickup" if isinstance(order.fulfillment, Pickup) else "delivery"
    return f"Draft for {method}: {total} cents."


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--delivery",
        action="store_true",
        help="Try a delivery address instead of a pickup store.",
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()
    agent = Agent(model=Claude(id="claude-sonnet-4-6"), tools=[preview_order])
    destination = (
        "Deliver to 12 Sample Street, Testville. Leave at reception."
        if args.delivery
        else "Pick up at the Lake Street store."
    )
    prompt = (
        "Use preview_order for two notebooks at 350 cents each and one pen at "
        f"125 cents. {destination} Report the total in cents and the fulfillment method."
    )
    result = asyncio.run(agent.arun(prompt)) if args.use_async else agent.run(prompt)
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The model skipped the order preview.")
    print(result.content)
