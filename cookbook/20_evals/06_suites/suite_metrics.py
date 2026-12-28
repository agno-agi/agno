"""Measure time to first text, calculator calls and cost for the math suite."""

from agno.eval import EvalSuite, cli
from agno.eval.metrics import Cost, FirstText, ToolCalls
from agno.scorer import OutputScorer

if __package__:
    from .math_tutor import CASES, agent
else:
    from math_tutor import CASES, agent

suite = EvalSuite(
    id="math",
    agent=agent,
    judge_model="openai:gpt-6.1-terra",
    cases=CASES,
    scorers=[OutputScorer(max_tool_calls=3)],
    metrics=[FirstText(percentile=50), FirstText(percentile=95), ToolCalls(), Cost()],
)

if __name__ == "__main__":
    raise SystemExit(cli(suite))
