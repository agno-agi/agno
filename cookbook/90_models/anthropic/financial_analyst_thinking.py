"""Combine Claude's interleaved thinking with a calculator and Yahoo Finance data."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude
    from agno.tools.calculator import CalculatorTools
    from agno.tools.yfinance import YFinanceTools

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
Look up AAPL and TSLA on Yahoo Finance. Label both prices as quotes that may be delayed.
If a price is missing, say so and stop.
Use the calculator for the share counts and the hypothetical return. Round money to cents.
""",
    )

    agent.print_response(task, stream=True)
