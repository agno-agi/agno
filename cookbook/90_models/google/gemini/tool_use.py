"""Give Gemini a web search tool and check the sources in its answer."""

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
    from agno.models.google import Gemini
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Gemini(id="gemini-3.7-flash"),
        tools=[WebSearchTools()],
        instructions="""\
Search for recent news and include the date and link for each story.
Choose reports from two different sources.
""",
    )
    prompt = "What are two recent developments in France's space program?"

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
