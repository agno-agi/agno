"""Compare a web guide with a YouTube tutorial on the same topic."""

from argparse import ArgumentParser
from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.searchapi import SearchApiTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--video", action="store_true", help="Search YouTube instead of Google."
    )
    args = parser.parse_args()

    if not environ.get("SEARCHAPI_API_KEY"):
        raise SystemExit("Set SEARCHAPI_API_KEY before running this example.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            SearchApiTools(
                num_results=3,
                enable_search_google=not args.video,
                enable_search_youtube=args.video,
            )
        ],
        instructions="""\
Use the available search tool to find a beginner tutorial.
Give a link and explain one exercise the reader can try.
""",
    )
    agent.print_response("How do I make a bar chart with Python?", stream=True)
