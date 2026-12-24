"""Combine a news search and a stock quote using two Groq agents."""

from agno.agent import Agent
from agno.models.groq import Groq
from agno.team import Team
from agno.tools.websearch import WebSearchTools
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    web_agent = Agent(
        name="Web Agent",
        role="Search the web for information",
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[WebSearchTools()],
        instructions="Always include sources",
    )

    finance_agent = Agent(
        name="Finance Agent",
        role="Get financial data",
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[YFinanceTools()],
        instructions="Use tables to display data",
    )

    agent_team = Team(
        members=[web_agent, finance_agent],
        model=Groq(id="openai/gpt-oss-120b"),
        instructions="""\
Always include sources.
Use tables to display data.
""",
        show_members_responses=False,
    )

    agent_team.print_response(
        input="Summarize the latest news about Nvidia and share its stock price.",
        stream=True,
    )
