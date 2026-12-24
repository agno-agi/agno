"""Write one short story with Cohere and choose how to receive it."""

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

    from agno.models.cohere import Cohere

    agent = Agent(model=Cohere(id="command-a-03-2025"))
    prompt = "Write a two-sentence horror story about a clock that stops at noon."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
