"""Find the Python tutorial with web search through Neosantara."""

import asyncio
from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.neosantara import Neosantara
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Neosantara(id="grok-4.1-fast-non-reasoning"),
        tools=[WebSearchTools(enable_news=False)],
    )
    prompt = (
        "Find the official Python tutorial with web_search. Give me its title and URL."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
