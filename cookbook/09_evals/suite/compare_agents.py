"""Compare one prompt change. Run with --list to inspect the suite offline."""

import sys

from agno.agent import Agent
from agno.eval import Case, EvalSuite, cli
from agno.scorer import OutputScorer

model = "openai:gpt-6.1-terra"
original = Agent(
    id="returns",
    model=model,
    instructions="Returns are accepted within 30 days. Answer in one sentence.",
)
revised = Agent(
    id="returns",
    model=model,
    instructions="""Returns are accepted within 30 days. Answer in one sentence.
    Include the phrase '30 days' and link to /returns for instructions.""",
)
suite = EvalSuite(
    id="return-policy",
    agent=original,
    cases=[
        Case("deadline", "How long do I have to return a lamp?"),
        Case("shipping", "Where can I find the return instructions?"),
    ],
    scorers=[
        OutputScorer(name="window", required=["30 days"]),
        OutputScorer(name="link", required=["/returns"]),
    ],
)

if __name__ == "__main__":
    if "--list" in sys.argv:
        raise SystemExit(cli(suite))

    baseline = suite.run()
    candidate = suite.run(agent=revised)
    comparison = candidate.compare(baseline)
    print(comparison.summary.model_dump_json(indent=2))
    for row in comparison.cases:
        print(row.name, row.outcome)
        for check in row.scorers:
            if check.candidate:
                print(
                    " ",
                    check.name,
                    check.candidate.status,
                    check.candidate.reason or "",
                )
