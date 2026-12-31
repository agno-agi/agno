"""Explain quantum computing with YAPI."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.yapi import YAPI

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    agent = Agent(model=YAPI(id="deepseek/deepseek-v4-flash"))
    prompt = "Explain quantum computing in simple terms using a concrete example."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
