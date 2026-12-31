"""Find an event in France using the Cerebras OpenAI-compatible endpoint and web search."""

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

    from agno.models.cerebras import CerebrasOpenAI
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=CerebrasOpenAI(id="gpt-oss-120b"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search for an event in France with a published schedule.
Give the event name, location, date and a link to the organizer.
If the date is unclear, say so.
""",
    )
    question = (
        "Find a public event in France and tell me when and where it takes place."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
