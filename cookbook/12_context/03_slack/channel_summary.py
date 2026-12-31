"""Read a Slack channel and optionally post a greeting to a test channel."""

import argparse
import asyncio
import os

from agno.agent import Agent
from agno.context.slack import SlackContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--post", action="store_true", help="Post to SLACK_WRITE_CHANNEL."
    )
    args = parser.parse_args()
    channel = os.getenv("SLACK_READ_CHANNEL", "#agents")
    destination = os.getenv("SLACK_WRITE_CHANNEL", "").strip() if args.post else ""
    if args.post and not destination:
        parser.error("Set SLACK_WRITE_CHANNEL to a test channel before using --post.")
    slack = SlackContextProvider(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        write=bool(destination),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=slack.get_tools(),
        instructions=slack.instructions(),
    )

    await agent.aprint_response(
        f"Use query_slack to read the three latest messages in {channel}. "
        "For each message, give the author and a one-line quote.",
        stream=True,
    )

    if destination:
        await agent.aprint_response(
            f"Use update_slack to post 'Hello from agno.context' to {destination}.",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
