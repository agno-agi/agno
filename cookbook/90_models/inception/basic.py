"""Write a two-sentence mystery with Inception Mercury 2."""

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

    from agno.models.inception import Inception

    agent = Agent(model=Inception(id="mercury-2"))
    question = "Write a two-sentence mystery set on a deserted island."
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=not args.buffered))
    else:
        agent.print_response(question, stream=not args.buffered)
