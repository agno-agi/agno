"""Search for a recent rail story with Cohere."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--stream", action="store_true", help="Print the reply as it arrives."
    )
    args = parser.parse_args()

    from agno.models.cohere import Cohere
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Cohere(id="command-a-03-2025"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    prompt = "Search for one recent rail story in France. Include a publication date and a link to the source."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
