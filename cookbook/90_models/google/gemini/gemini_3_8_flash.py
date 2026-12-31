"""Use Gemini 3.8 Flash with a web search tool."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import Gemini
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    agent = Agent(model=Gemini(id="gemini-3.8-flash"), tools=[WebSearchTools()])
    prompt = (
        "Search for the latest developments in AI agents and summarize the top three."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
