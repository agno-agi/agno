"""Compare a domain lookup with a company name search."""

import asyncio
from argparse import ArgumentParser
from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--search", action="store_true", help="Find matching domains by company name."
    )
    args = parser.parse_args()
    key = "BRANDFETCH_CLIENT_ID" if args.search else "BRANDFETCH_API_KEY"
    if not environ.get(key):
        raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.brandfetch import BrandfetchTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            BrandfetchTools(
                enable_search_by_identifier=not args.search,
                enable_search_by_brand=args.search,
            )
        ],
        instructions="""\
Use the available lookup tool. Show the company name, domain and a link if available.
Report missing data rather than filling it in.
""",
    )
    question = "Search for Agno by name." if args.search else "Look up agno.com."
    asyncio.run(agent.aprint_response(question, stream=True))
