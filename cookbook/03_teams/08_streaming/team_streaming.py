"""Compare the same market data request across three streaming APIs."""

import argparse
import asyncio

from agno.agent import Agent
from agno.run.team import RunContentEvent, RunErrorEvent
from agno.team import Team, TeamMode
from agno.tools.yfinance import YFinanceTools

price = Agent(
    name="Price checker",
    id="price",
    model="openai:gpt-6.1-terra",
    role="Look up the latest available price for the requested ticker.",
    tools=[YFinanceTools(enable_stock_price=True)],
)
news = Agent(
    name="News reader",
    id="news",
    model="openai:gpt-6.1-terra",
    role="Use company news to find one recent headline and its source.",
    tools=[YFinanceTools(enable_stock_price=False, enable_company_news=True)],
)

team = Team(
    mode=TeamMode.coordinate,
    model="openai:gpt-6.1-terra",
    members=[price, news],
    instructions="""\
Request the quote from Price checker and a headline from News reader.
Present both with sources. Report missing information and avoid investment advice.
""",
    show_members_responses=True,
)

question = "Show the latest available NVDA price and one recent headline about the "
"company."


async def render_stream() -> None:
    async for event in team.arun(question, stream=True):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["sync", "async", "events"], default="sync", nargs="?"
    )
    args = parser.parse_args()
    if args.mode == "sync":
        team.print_response(question, stream=True)
    elif args.mode == "async":
        asyncio.run(
            team.aprint_response(question, stream=True, show_member_responses=False)
        )
    else:
        asyncio.run(render_stream())
