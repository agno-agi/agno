"""Find recent news from France with GPT-OSS on Fireworks."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.models.fireworks import Fireworks
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Fireworks(id="accounts/fireworks/models/gpt-oss-120b"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search the web for a recent news story from France.
Summarize it in two sentences. Include a publication date and a source URL.
If you cannot verify the date, say so.
""",
    )
    question = "What has happened recently in France?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=True))
    else:
        agent.print_response(question, stream=True)
