"""Search for recent news from France using AI/ML API."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--buffered", action="store_true", help="Wait for the complete answer."
    )
    args = parser.parse_args()

    from agno.models.aimlapi import AIMLAPI
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=AIMLAPI(id="gpt-5.6-luna"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search the web for a recent news story about France.
Summarize the story in two sentences and link to the article.
Include the publication date if the source gives one.
""",
    )
    question = "What has happened recently in France?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=not args.buffered))
    else:
        agent.print_response(question, stream=not args.buffered)
