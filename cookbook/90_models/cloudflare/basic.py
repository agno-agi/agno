"""Write a two-sentence mystery using Cloudflare Workers AI."""

import asyncio
from argparse import ArgumentParser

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

    from agno.models.cloudflare import Cloudflare

    agent = Agent(model=Cloudflare(id="@cf/meta/llama-3.3-70b-instruct-fp8-fast"))
    question = "Write a two-sentence mystery set at a train station."
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
