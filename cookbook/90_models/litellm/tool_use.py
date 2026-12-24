"""Look up a workshop ticket price with a local tool through LiteLLM."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent


def ticket_price() -> int:
    """Return the current price of one workshop ticket in dollars."""
    return 24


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

    agent = Agent(
        model=LiteLLM(id="openai/gpt-6.1-terra", temperature=None, top_p=None),
        tools=[ticket_price],
    )
    question = "Look up the workshop ticket price. How much do three tickets cost?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
