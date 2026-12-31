"""Plan a market comparison and delegate web and price lookups asynchronously."""

import asyncio

from agno.agent import Agent
from agno.team import Team
from agno.tools.reasoning import ReasoningTools


async def main() -> None:
    from agno.tools.websearch import WebSearchTools
    from agno.tools.yfinance import YFinanceTools

    researcher = Agent(
        name="Researcher",
        role="Find dated announcements about US auto tariffs and cite the sources.",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
    )
    analyst = Agent(
        name="Analyst",
        role="Compare closing prices for Ford and GM over the same dates.",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools(enable_historical_prices=True)],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher, analyst],
        tools=[ReasoningTools(add_instructions=True)],
        instructions="""\
Use the planning tools to decide which dates to compare.
Ask the researcher for an announcement and the analyst for prices around it.
Check the dates and flag missing evidence. Avoid causal claims from prices alone.
""",
    )
    response = await team.arun(
        "How did Ford and GM shares move around a recent US auto tariff announcement?"
    )
    response.raise_for_status()
    for call in response.tools or []:
        print("Leader called", call.tool_name)
    print(response.content)


if __name__ == "__main__":
    asyncio.run(main())
