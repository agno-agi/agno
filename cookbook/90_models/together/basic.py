"""Write one short story with Together and choose how to receive it."""

import asyncio
from argparse import ArgumentParser
from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--stream", action="store_true", help="Print the reply as it arrives."
    )
    args = parser.parse_args()

    if not environ.get("TOGETHER_MODEL_ID"):
        parser.error("Set TOGETHER_MODEL_ID to a chat model available to your account.")

    from agno.models.together import Together

    agent = Agent(model=Together(id=environ["TOGETHER_MODEL_ID"]))
    prompt = "Write a two-sentence horror story about a clock that stops at noon."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
