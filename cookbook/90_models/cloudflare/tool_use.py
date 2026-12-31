"""Search for news from France through Cloudflare Workers AI."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.cloudflare import Cloudflare
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Cloudflare(id="@cf/zai-org/glm-4.7-flash"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        add_datetime_to_context=True,
        instructions="""\
Search for a recent news story about France.
Summarize it in two sentences. Include the publication date and source URL.
If the date is unclear, say so.
""",
    )
    question = "What has happened recently in France?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
