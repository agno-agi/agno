"""Find a recent Python release with Claude through a local Nexus gateway and web search."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.nexus import Nexus
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the full response."
    )
    args = parser.parse_args()

    # This placeholder is for the local gateway without client authentication.
    agent = Agent(
        model=Nexus(id="anthropic/claude-sonnet-4-6", api_key="nexus-local"),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
        instructions="""\
Search python.org for a recent stable Python release.
Report the version, date and announcement URL. Say if the results lack a date.
""",
    )
    question = "Which recent Python release did you find?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question, stream=not args.no_stream))
    else:
        agent.print_response(question, stream=not args.no_stream)
