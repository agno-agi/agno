"""Pair recent Slack topics with public references from Parallel."""

import asyncio
import os

from agno.agent import Agent
from agno.context.slack import SlackContextProvider
from agno.context.web import ParallelBackend, WebContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    channel = os.getenv("SLACK_READ_CHANNEL", "#agents")
    model = OpenAIResponses(id="gpt-6.1-terra")
    slack = SlackContextProvider(model=model, write=False)
    web = WebContextProvider(backend=ParallelBackend(), model=model)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[*slack.get_tools(), *web.get_tools()],
        instructions="""\
Use query_slack to identify two topics from the ten most recent messages.
For each topic, use query_web to find a recent article or release.
Link to the source or say if you could not find one.
Use only public terms in web searches. Keep private names, messages and code out of queries.
""",
    )
    await agent.aprint_response(
        f"Prepare a short engineering briefing based on {channel}. "
        "Give each topic one sentence of context and a link if available.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
