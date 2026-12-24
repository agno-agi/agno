"""Search for news from France through a Requesty route."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.models.requesty import Requesty
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Requesty(id="openai/gpt-5.6-luna"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search for a recent news story about France.
Summarize it in two sentences. Include the publication date and source URL.
If the date is unclear, say so.
""",
    )
    question = "What has happened recently in France?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=True))
    else:
        agent.print_response(question, stream=True)
