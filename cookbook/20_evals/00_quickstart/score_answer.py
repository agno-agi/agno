"""Check whether two sample answers include the return window and the policy link."""

from agno.run.agent import RunOutput
from agno.scorer import OutputScorer

if __name__ == "__main__":
    scorer = OutputScorer(required=["30 days", "/returns"])
    answers = [
        "You can return the lamp within 30 days.",
        "You can return the lamp within 30 days. See /returns for instructions.",
    ]

    for answer in answers:
        result = scorer.score(RunOutput(content=answer))
        print(answer)
        print("PASS" if result.passed else f"FAIL: {result.reason}")
