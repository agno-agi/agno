"""Use a LiteLLM agent to fetch a quote from Yahoo Finance."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.litellm import LiteLLM
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model=LiteLLM(id="openai/gpt-6.1-terra", temperature=None, top_p=None),
        tools=[YFinanceTools(include_tools=["get_current_stock_price"])],
    )
    question = (
        "Look up the latest TSLA quote. Report the price or say it is unavailable."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
