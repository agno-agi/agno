"""Find a recent development in AI gateways through Portkey."""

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
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.portkey import Portkey
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Portkey(
            id=environ["PORTKEY_MODEL_ID"], portkey_api_key=environ["PORTKEY_API_KEY"]
        ),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search the web for a recent development in AI gateways.
Summarize it in two sentences. Include a publication date and a source URL.
If you cannot verify the date, say so.
""",
    )
    question = "What has changed recently in AI gateways?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
