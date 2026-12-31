"""Find research on attention or look inside a single paper."""

from argparse import ArgumentParser
from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.valyu import ValyuTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--paper", action="store_true", help="Search inside Attention Is All You Need."
    )
    args = parser.parse_args()

    if not environ.get("VALYU_API_KEY"):
        raise SystemExit("Set VALYU_API_KEY before running this example.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            ValyuTools(
                enable_academic_search=not args.paper,
                enable_web_search=False,
                enable_paper_search=args.paper,
                max_results=3,
            )
        ],
        instructions="""\
Use the available research tool and support the answer with the returned paper links.
If the search fails, explain what you could not check.
""",
    )
    agent.print_response(
        "How does multi-head attention work in https://arxiv.org/abs/1706.03762?"
        if args.paper
        else "Find three papers about attention mechanisms in machine translation.",
        stream=True,
    )
