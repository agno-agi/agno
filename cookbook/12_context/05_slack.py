"""Read a Slack channel and optionally post a greeting to a test channel."""

import asyncio
import os

from agno.agent import Agent
from agno.context.slack import SlackContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    channel = os.getenv("SLACK_READ_CHANNEL", "#agents")
    destination = os.getenv("SLACK_WRITE_CHANNEL", "").strip()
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
