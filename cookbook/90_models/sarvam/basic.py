"""Ask Sarvam for a short story with reasoning disabled."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.sarvam import Sarvam

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    agent = Agent(model=Sarvam(id="sarvam-105b", reasoning_effort="none"))
    prompt = "Write a two-sentence horror story set in a library."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
