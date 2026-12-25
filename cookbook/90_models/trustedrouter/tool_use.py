"""Ask TrustedRouter to summarize recent news with a web search tool."""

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

    from agno.models.trustedrouter import TrustedRouter
    from agno.tools.websearch import WebSearchTools

    agent = Agent(model=TrustedRouter(), tools=[WebSearchTools()])
    prompt = (
        "Search the web for two recent news stories from France and cite both sources."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
