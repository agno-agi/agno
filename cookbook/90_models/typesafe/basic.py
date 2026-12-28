"""Route a support ticket and inspect Jev’s probabilities and token usage."""

from agno.models.decision import Choice, Noul, Score
from agno.models.typesafe import Jev

jev = Jev()

questions = {
    "urgent": Noul(
        instructions="Does the customer need this resolved today?",
        yes="They are losing money or have a deadline today",
        no="It can wait its turn in the queue",
    ),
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
        levels={
            "Cosmetic": "Appearance only, nothing is broken",
            "Degraded": "A task fails but a workaround exists",
            "Outage": "Customers cannot use the product",
        },
    ),
}

ticket = "Checkout has returned 500 errors for an hour and our sale launches tomorrow morning."

if __name__ == "__main__":
    result = jev.decide(state=ticket, questions=questions)

    for name, answer in result.items():
        if answer.type == "choice":
            print(f"{name}: {answer.value} {answer.probabilities}")
        elif answer.type == "score":
            print(f"{name}: {answer.label} (score={answer.value:.2f})")
        else:
            print(f"{name}: {answer.value} (p={answer.probability:.2f})")
    print(f"Input tokens: {result.metrics.input_tokens if result.metrics else 0}")
