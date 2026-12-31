"""Write a two-sentence story through Ramp Router’s Responses API."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shorthand", action="store_true", help="Select Router using a model string."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.models.ramp import RampRouter

    agent = Agent(
        model="ramp:gpt-5.6-luna" if args.shorthand else RampRouter(id="gpt-5.6-luna")
    )
    prompt = "Write a two-sentence horror story set in a library."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
