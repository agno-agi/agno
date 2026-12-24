"""Combine reasoning tools and Yahoo Finance to analyze Tesla with xAI."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.xai import xAI
    from agno.tools.reasoning import ReasoningTools
    from agno.tools.yfinance import YFinanceTools

    reasoning_agent = Agent(
        model=xAI(id="grok-4.3"),
        tools=[
            ReasoningTools(add_instructions=True, add_few_shot=True),
            YFinanceTools(
                enable_company_info=True,
                enable_stock_fundamentals=True,
                enable_analyst_recommendations=True,
                enable_company_news=True,
            ),
        ],
        instructions="""\
Use the reasoning tools to plan the lookups and check the resulting figures.
Compare reported company data with analyst opinions and one recent headline.
Flag missing dates or delayed quotes. Give a short factual summary.
""",
    )

    result = reasoning_agent.run(
        "Which parts of a TSLA briefing are facts and which are estimates?"
    )
    result.raise_for_status()
    print(result.content)
    print("Tools used", [tool.tool_name for tool in result.tools or []])
