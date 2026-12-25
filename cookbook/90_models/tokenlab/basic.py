"""Write a two-sentence science fiction story through TokenLab."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.models.tokenlab import TokenLab

    agent = Agent(model=TokenLab(id="gpt-5.6-luna"))
    prompt = "Write a two-sentence science fiction story about a lost satellite."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
