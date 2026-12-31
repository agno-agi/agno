"""Look up the AAPL quote with the native Meta Llama API and Yahoo Finance."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--stream", action="store_true", help="Print the reply as it arrives."
    )
    args = parser.parse_args()

    from agno.models.meta import Llama
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model=Llama(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
        tools=[YFinanceTools(enable_stock_price=True)],
    )
    prompt = "Use the price tool to report the latest available AAPL quote. Note that the quote may be delayed."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
