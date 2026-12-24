"""Combine a news search and a stock quote using two Groq agents."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq
    from agno.team import Team
    from agno.tools.websearch import WebSearchTools
    from agno.tools.yfinance import YFinanceTools

    web_agent = Agent(
        name="Web Agent",
        role="Find a recent Nvidia news report and cite its publication date and URL.",
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[WebSearchTools(enable_search=False, fixed_max_results=3)],
    )

    finance_agent = Agent(
        name="Finance Agent",
        role="Look up the latest available NVDA quote on Yahoo Finance.",
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[YFinanceTools()],
    )

    agent_team = Team(
        members=[web_agent, finance_agent],
        model=Groq(id="openai/gpt-oss-120b"),
        instructions="""\
Ask both specialists for their findings.
Put the dated headline, source link and quote in a table.
Label the quote as potentially delayed.
""",
        show_members_responses=False,
    )

    agent_team.print_response(
        input="Summarize the latest news about Nvidia and share its stock price.",
        stream=True,
    )
