"""Ask Perplexity to rate a checkout outage and choose the team to handle it."""

from agno.models.decision import Choice, Noul, Score
from agno.models.perplexity import PerplexityDecisions

model = PerplexityDecisions()

questions = {
    "urgent": Noul(instructions="Does the customer need this resolved today?"),
    "area": Choice(
        instructions="Which team owns this ticket?",
        options=["billing", "technical", "sales"],
    ),
    "severity": Score(
        instructions="How badly is the product affected?",
        levels=["Cosmetic", "Degraded", "Outage"],
    ),
}

if __name__ == "__main__":
    result = model.decide(
        state="Checkout has returned 500 errors for an hour and our sale launches tomorrow morning.",
        questions=questions,
    )

    for name, answer in result.items():
        if answer.type == "choice":
            print(f"{name}: {answer.value} {answer.probabilities}")
        elif answer.type == "score":
            print(f"{name}: {answer.label} (score={answer.value:.2f})")
        else:
            print(f"{name}: {answer.value} (p={answer.probability:.2f})")
