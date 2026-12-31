"""Use a Jev agent to fill a support ticket and inspect the underlying decisions."""

import asyncio
from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from agno.models.decision import Choice, Score
from agno.models.typesafe import Jev
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class Ticket(BaseModel):
    """Triage a customer support ticket."""

    area: Annotated[
        Literal["billing", "technical", "sales"],
        Choice(
            options={
                "billing": "Payments, invoices, refunds",
                "technical": "Bugs, outages, errors",
                "sales": "Pricing, plans, upgrades",
            }
        ),
    ] = Field(description="Which team owns this ticket")
    urgent: bool = Field(
        description="The customer is losing money or has a deadline today"
    )
    severity: Annotated[
        int,
        Score(
            levels={
                "Cosmetic": "Appearance only, nothing is broken",
                "Degraded": "A task fails but a workaround exists",
                "Outage": "Customers cannot use the product",
            }
        ),
    ] = Field(description="How badly the product is affected")


agent = Agent(model=Jev(), output_schema=Ticket)

ticket = "Checkout has returned 500 errors for an hour and our sale launches tomorrow morning."

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    if args.use_async:
        run = asyncio.run(agent.arun(ticket))
    else:
        run = agent.run(ticket)
    run.raise_for_status()
    print(run.content)
    for name, answer in (run.decisions or {}).items():
        print(f"{name}: {answer}")
