"""Build a stock report with a Groq reasoning model and Yahoo Finance."""

from agno.agent import Agent
from agno.models.groq import Groq
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    finance_agent = Agent(
        model=Groq(id="deepseek-r1-distill-llama-70b-specdec"),
        tools=[YFinanceTools()],
        instructions="""\
Use tables to display data where possible.
Always call the tool before you answer.
""",
        add_datetime_to_context=True,
    )

    finance_agent.print_response(
        "Write a report on NVDA with stock price, analyst recommendations, and stock fundamentals.",
        stream=True,
    )
