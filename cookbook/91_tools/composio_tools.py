"""Preview a GitHub star for agno-agi/agno, or apply it through Composio."""

from argparse import ArgumentParser
from os import getenv
from typing import Callable

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--star",
        action="store_true",
        help="Star agno-agi/agno using your connected GitHub account.",
    )
    args = parser.parse_args()

    if not args.star:
        print("Preview: star agno-agi/agno. Use --star to make this change on GitHub.")
    else:
        if not getenv("OPENAI_API_KEY"):
            parser.error("Set OPENAI_API_KEY and connect GitHub to Composio first.")

        try:
            from composio_agno import Action, ComposioToolSet
        except ImportError:
            parser.error(
                "Install a composio-agno release with Action and ComposioToolSet."
            )

        tools = ComposioToolSet().get_tools(
            actions=[Action.GITHUB_STAR_A_REPOSITORY_FOR_THE_AUTHENTICATED_USER]
        )

        def check_repository(function_call: Callable, arguments: dict):
            if arguments != {"owner": "agno-agi", "repo": "agno"}:
                raise ValueError("Only agno-agi/agno was approved.")
            return function_call(**arguments)

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=tools,
            tool_hooks=[check_repository],
            tool_call_limit=1,
        )
        result = agent.run(
            "Star the GitHub repository with owner agno-agi and repo agno."
        )
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise RuntimeError("Could not confirm the star. Check your GitHub account.")
        print(result.tools[0].result)
