"""Explain how black holes form with AI/ML API."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--buffered", action="store_true", help="Wait for the complete answer."
    )
    args = parser.parse_args()

    from agno.models.aimlapi import AIMLAPI

    agent = Agent(model=AIMLAPI(id="openai/gpt-5-2"))
    question = "Explain how a massive star can become a black hole in two sentences."
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=not args.buffered))
    else:
        agent.print_response(question, stream=not args.buffered)
