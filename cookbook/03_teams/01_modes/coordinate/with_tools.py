"""Delegate news and stock lookup to members with different tools."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.tools.hackernews import HackerNewsTools
from agno.tools.yfinance import YFinanceTools

news = Agent(
    name="News reader",
    id="news",
    model="openai:gpt-6.1-terra",
    role="Get the top three Hacker News stories. Return titles and links.",
    tools=[HackerNewsTools(enable_get_user_details=False)],
)
finance = Agent(
    name="Price checker",
    id="finance",
    model="openai:gpt-6.1-terra",
    role="Look up the requested ticker and report the price or a missing quote.",
    tools=[YFinanceTools(enable_stock_price=True)],
)

team = Team(
    mode=TeamMode.coordinate,
    model="openai:gpt-6.1-terra",
    members=[news, finance],
    instructions="""\
Ask the News reader for headlines and the Price checker for the quote.
Keep the two results separate. Avoid implying a link between them.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Show the top three Hacker News headlines and the latest available NVDA price.",
        stream=True,
    )
