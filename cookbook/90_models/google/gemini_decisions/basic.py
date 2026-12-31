"""Ask Gemini to rate a checkout outage and choose the team to handle it."""

import asyncio
from argparse import ArgumentParser

from agno.models.decision import Choice, Noul, Score
from agno.models.google import GeminiDecisions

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

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    if args.use_async:
        result = asyncio.run(model.adecide(state=ticket, questions=questions))
    else:
        result = model.decide(state=ticket, questions=questions)

    for name, answer in result.items():
        if answer.type == "choice":
            print(f"{name}: {answer.value} {answer.probabilities}")
        elif answer.type == "score":
            print(f"{name}: {answer.label} (score={answer.value:.2f})")
        else:
            print(f"{name}: {answer.value} (p={answer.probability:.2f})")
