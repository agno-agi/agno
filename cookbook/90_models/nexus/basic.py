"""Ask Claude for a short mystery through a local Nexus gateway."""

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

    from agno.models.nexus import Nexus

    # The local gateway has no client authentication. Use a placeholder token here.
    agent = Agent(model=Nexus(id="anthropic/claude-sonnet-4-6", api_key="nexus-local"))
    question = "Tell a two-sentence mystery set in a theater."
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
