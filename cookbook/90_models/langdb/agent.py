"""Use a LangDB model to compare two quotes from Yahoo Finance."""

from argparse import ArgumentParser
from os import environ

from agno.agent import Agent
from agno.models.langdb import LangDB

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model=LangDB(id=environ["LANGDB_MODEL_ID"]),
        tools=[YFinanceTools(include_tools=["get_current_stock_price"])],
        instructions="""\
Look up each ticker using the stock price tool.
Show the ticker and quoted price in a table. Mark missing prices as unavailable.
""",
    )
    agent.print_response(
        "Compare the latest quotes for NVDA and TSLA.", stream=args.stream
    )
