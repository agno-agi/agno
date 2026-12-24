"""Use Gemini to search Slack and summarize a related screenshot."""

import asyncio
import os

from agno.agent import Agent
from agno.context.slack import SlackContextProvider


async def main() -> None:
    from agno.models.google import Gemini

    channel = os.getenv("SLACK_READ_CHANNEL", "#agents")
    slack = SlackContextProvider(
        model=Gemini(id="gemini-3.5-flash"),
        enable_media_tools=True,
        write=False,
    )
    agent = Agent(
        model=Gemini(id="gemini-3.5-flash"),
        tools=slack.get_tools(),
        instructions=slack.instructions(),
    )
    await agent.aprint_response(
        f"Find recent discussions about deployments in {channel}. "
        "Use channel history if search is unavailable. Summarize three results. "
        "If a message includes a screenshot, describe what it shows.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
