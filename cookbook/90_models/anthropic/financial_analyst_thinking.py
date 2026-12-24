"""Combine Claude's interleaved thinking with a calculator and Yahoo Finance data."""

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.tools.calculator import CalculatorTools
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    task = (
        "Split a hypothetical $50,000 equally between Apple and Tesla at today's "
        "prices. Allow fractional shares. Show the share counts, then calculate "
        "the portfolio value and return if both stocks rise by 15%."
    )

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5",
            thinking={"type": "enabled", "budget_tokens": 2048},
            betas=["interleaved-thinking-2025-05-14"],
        ),
        tools=[CalculatorTools(), YFinanceTools()],
        instructions="""\
Look up both stock prices and state the date and source.
Use the calculator for all arithmetic and show the formulas.
""",
    )

    agent.print_response(task, stream=True)
