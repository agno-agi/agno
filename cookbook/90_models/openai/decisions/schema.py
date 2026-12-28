"""Fill a support ticket with OpenAI and handle a refused question."""

import asyncio
from argparse import ArgumentParser
from typing import Literal, Optional

from agno.exceptions import DecisionRefusedError
from agno.models.decision import Score
from agno.models.openai import OpenAIDecisions
from pydantic import BaseModel, Field
from typing_extensions import Annotated


class Ticket(BaseModel):
    """Triage a support ticket."""

    urgent: bool = Field(description="Does the customer need this resolved today?")
    area: Literal["billing", "technical", "sales"] = Field(
        description="Which team owns this ticket?"
    )
    severity: Optional[
        Annotated[int, Score(levels=["Cosmetic", "Degraded", "Outage"])]
    ] = Field(default=None, description="How badly is the product affected?")


model = OpenAIDecisions(id="gpt-6-luna")

ticket = "Checkout has returned 500 errors for an hour and our sale launches tomorrow morning."

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--allow-refusals",
        action="store_true",
        help="Use None if the provider declines to rate the optional severity.",
    )
    args = parser.parse_args()

    try:
        if args.use_async:
            result = asyncio.run(
                model.adecide(ticket, Ticket, allow_refusals=args.allow_refusals)
            )
        else:
            result = model.decide(ticket, Ticket, allow_refusals=args.allow_refusals)
    except DecisionRefusedError as error:
        raise SystemExit(f"Refused questions: {error.refused}") from error

    print(result.output)
    print(f"Urgent probability: {result['urgent'].probability:.2f}")
    print(f"Area: {result.output.area} (p={result['area'].probability:.2f})")
