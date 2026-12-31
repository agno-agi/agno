"""Summarize five Hacker News stories with GPT-5 mini and vary reasoning effort."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.hackernews import HackerNewsTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--high-effort", action="store_true", help="Request high reasoning effort."
    )
    args = parser.parse_args()

    agent = Agent(
        model=OpenAIResponses(
            id="gpt-5-mini",
            reasoning_effort="high" if args.high_effort else None,
        ),
        tools=[HackerNewsTools(enable_get_user_details=False)],
    )
    agent.print_response(
        "Get the top five Hacker News stories. Compare their topics in a table "
        "with the title and URL of each story. Flag any missing URLs.",
        stream=True,
    )
