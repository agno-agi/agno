"""Ask Portkey how an AI gateway routes requests."""

import asyncio
from argparse import ArgumentParser
from os import environ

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

    from agno.models.portkey import Portkey

    agent = Agent(
        model=Portkey(
            id=environ["PORTKEY_MODEL_ID"], portkey_api_key=environ["PORTKEY_API_KEY"]
        )
    )
    question = "What is Portkey and why would I use it as an AI gateway?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
