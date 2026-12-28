"""Write one two-sentence story with Mistral and choose how to receive it."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

prompt = "Write a two-sentence horror story about a clock that stops at noon."

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--stream", action="store_true", help="Print the story as it arrives."
    )
    parser.add_argument(
        "--model", default="mistral-small-latest", help="Mistral model ID"
    )
    args = parser.parse_args()

    from agno.models.mistral import MistralChat

    agent = Agent(model=MistralChat(id=args.model))
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
