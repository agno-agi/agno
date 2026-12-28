"""List the math cases with --list or run just the calculator case with --tag smoke."""

import sys

from agno.agent import Agent
from agno.eval import Case, EvalSuite, cli
from agno.tools.calculator import CalculatorTools

agent = Agent(
    id="math-tutor",
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the calculator tools for any arithmetic.",
)

CASES = (
    Case(
        name="factorial_uses_calculator",
        input="What is 10! (ten factorial)?",
        tags=("smoke",),
        criteria="States that 10! equals 3628800.",
        expected_tool_calls=("factorial",),
    ),
    Case(
        name="explains_compound_interest",
        input="Explain compound interest in one short paragraph.",
        criteria="Explains that interest is earned on both the principal and previously earned interest.",
    ),
)

suite = EvalSuite(
    id="math-tutor", agent=agent, cases=CASES, judge_model="openai:gpt-6.1-terra"
)

if __name__ == "__main__":
    sys.exit(cli(suite))
