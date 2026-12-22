"""Run python evaluate.py --list offline. Running the answer suite uses a model."""

from agno.agent import Agent
from agno.eval import Case, EvalSuite, cli
from agno.scorer import JudgeScorer, OutputScorer
from search import products

model = "openai:gpt-6.1-terra"
assistant = Agent(
    id="support", model=model, instructions="The return window is 30 days."
)
answers = EvalSuite(
    id="answers",
    agent=assistant,
    short_circuit=True,
    scorers=[
        OutputScorer(required=["30"]),
        JudgeScorer(
            model=model, reference={"return_window_days": 30}, use_case_criteria=True
        ),
    ],
    cases=(
        Case.inherit(
            "returns",
            "How long do I have to return a lamp?",
            criteria="Give the correct window without inventing fees.",
            tags=("smoke",),
        ),
    ),
)


if __name__ == "__main__":
    raise SystemExit(cli([products, answers]))
