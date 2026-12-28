"""
Gemini Decisions
================

Ticket triage on Google's Gemini Decisions API: a yes/no, a pick-one and a
rating answered in one request, each with probabilities instead of text.
"""

import asyncio

from agno.models.decision import Choice, Noul, Score
from agno.models.google import GeminiDecisions

# ---------------------------------------------------------------------------
# Create Model
# ---------------------------------------------------------------------------

model = GeminiDecisions(id="gemini-decision-1")

questions = {
    "urgent": Noul(instructions="Does the customer need this resolved today?"),
    "area": Choice(
        instructions="Which team owns this ticket?",
        options={
            "billing": "Payments, invoices, refunds",
            "technical": "Bugs, outages, errors",
            "sales": "Pricing, plans, upgrades",
        },
    ),
    "severity": Score(
        instructions="How badly is the product affected?",
        levels=["Cosmetic", "Degraded", "Outage"],
    ),
}

ticket = "Checkout has returned 500 errors for an hour and our sale launches tomorrow morning."

# ---------------------------------------------------------------------------
# Run Model
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # --- Sync ---
    result = model.decide(state=ticket, questions=questions)
    print(f"Urgent: {result['urgent'].value} (p={result['urgent'].probability:.2f})")
    print(f"Area: {result['area'].value} {result['area'].probabilities}")
    print(
        f"Severity: {result['severity'].label} (score={result['severity'].value:.2f})"
    )

    # --- Async ---
    result = asyncio.run(model.adecide(state=ticket, questions=questions))
    print(f"Area (async): {result['area'].value}")
