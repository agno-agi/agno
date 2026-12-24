"""Compare reported company metrics with analyst views using xAI and YFinance."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.xai import xAI
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model=xAI(id="grok-4.3"),
        tools=[
            YFinanceTools(
                enable_company_info=True,
                enable_stock_fundamentals=True,
                enable_analyst_recommendations=True,
                enable_company_news=True,
            )
        ],
        instructions="""\
Use the finance tools to find the latest available company profile, price, fundamentals and news.
Report the source dates and currency where available. Flag missing values and delayed prices.
Keep analyst recommendations separate from reported figures.
""",
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Prepare a short TSLA briefing with a table of key figures, "
        "a summary of analyst views and one recent headline.",
        stream=True,
    )
