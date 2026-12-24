"""Use Nebius to look up a railway story in France."""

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
        "--no-stream", action="store_true", help="Wait for the completed reply."
    )
    args = parser.parse_args()

    if not environ.get("NEBIUS_MODEL_ID"):
        parser.error("Set NEBIUS_MODEL_ID to a model that supports tool calls.")

    from agno.models.nebius import Nebius
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Nebius(id=environ["NEBIUS_MODEL_ID"]),
        tools=[WebSearchTools(include_tools=["web_search"], fixed_max_results=3)],
        add_datetime_to_context=True,
    )
    prompt = "Search for one recent rail story in France. Include a publication date and a link to the source."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
