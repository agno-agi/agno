"""Check a market comparison with a research team and a Claude lead."""

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.team import Team
from agno.tools.reasoning import ReasoningTools
from agno.tools.websearch import WebSearchTools
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    researcher = Agent(
        name="Policy researcher",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        role="Find and cite dated US tariff announcements and company responses.",
    )
    analyst = Agent(
        name="Market analyst",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools(enable_historical_prices=True)],
        role="Compare closing prices over the same trading dates for both stocks.",
    )
    team = Team(
        model=Claude(id="claude-sonnet-4-6"),
        members=[researcher, analyst],
        tools=[ReasoningTools(add_instructions=True)],
        instructions="""\
Ask the researcher for a tariff date, then have the analyst check prices around it.
Use the reasoning tools to check the dates and report missing data.
Include sources and distinguish the observed changes from possible causes.
""",
        show_members_responses=True,
        add_datetime_to_context=True,
    )
    team.print_response(
        "Compare Ford (F) and General Motors (GM) in the week before and after "
        "a recent US auto tariff announcement. How did the companies respond?",
        stream=True,
    )
