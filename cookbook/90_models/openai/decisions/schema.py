"""
OpenAI Decisions With A Schema
==============================

Pass a pydantic model to `decide()` and each field becomes a question. The filled
instance is on `result.output`, and the probabilities stay on the result.
"""

import asyncio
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


# ---------------------------------------------------------------------------
# Create Model
# ---------------------------------------------------------------------------

model = OpenAIDecisions(id="gpt-6-luna")

ticket = "Checkout has returned 500 errors for an hour and our sale launches tomorrow morning."

# ---------------------------------------------------------------------------
# Run Model
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # --- Sync ---
    result = model.decide(ticket, Ticket)
    print(result.output)
    print(f"Urgent probability: {result['urgent'].probability:.2f}")

    # --- Async ---
    result = asyncio.run(model.adecide(ticket, Ticket))
    print(f"Area: {result.output.area} (p={result['area'].probability:.2f})")

    # --- Refusals ---
    # A question the provider declines raises by default, so a check cannot pass by accident.
    # OpenAI also declines when the input does not contain the answer. With allow_refusals=True
    # an Optional field is filled with None instead, and a required field still raises.
    try:
        lenient = model.decide(ticket, Ticket, allow_refusals=True)
        print(f"Severity: {lenient.output.severity}")
    except DecisionRefusedError as e:
        print(f"Refused: {e.refused}")
