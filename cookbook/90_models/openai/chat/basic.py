"""Run one prompt with a choice of streaming and asynchronous output."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

agent = Agent(model="openai:gpt-6.1-terra")

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Use the asynchronous API.",
    )
    args = parser.parse_args()

    prompt = "Write a two-sentence mystery about a missing library card."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
