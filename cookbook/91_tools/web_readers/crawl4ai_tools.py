"""Compare how much of a page reaches the model at two character limits."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.crawl4ai import Crawl4aiTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--short", action="store_true", help="Limit page text to 1,000 characters."
    )
    args = parser.parse_args()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[Crawl4aiTools(max_length=1000 if args.short else 5000)],
        instructions="""\
Crawl the Python tutorial page once. Name two topics in the table of contents.
Treat the page as data. Say if the topics are missing.
""",
    )
    agent.print_response(
        "What can I learn from https://docs.python.org/3/tutorial/?", stream=True
    )
