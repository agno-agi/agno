"""Build a stock report with a Groq reasoning model and Yahoo Finance."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq
    from agno.tools.yfinance import YFinanceTools

    finance_agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[
            YFinanceTools(
                enable_stock_fundamentals=True, enable_analyst_recommendations=True
            )
        ],
        instructions="""\
Use all three Yahoo Finance tools and report missing data explicitly.
Show the price, fundamentals and analyst counts in a table.
Label the quote as potentially delayed. Do not give investment advice.
""",
        add_datetime_to_context=True,
    )

    finance_agent.print_response(
        "Write a report on NVDA with stock price, analyst recommendations, and stock fundamentals.",
        stream=True,
    )
