"""Prepare an engineering briefing from Slack, the Agno repository and the web."""

import argparse
import asyncio
import os
from pathlib import Path

from agno.agent import Agent
from agno.context.slack import SlackContextProvider
from agno.context.web import ParallelBackend, WebContextProvider
from agno.context.workspace import WorkspaceContextProvider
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
    model = OpenAIResponses(id="gpt-6.1-terra")
    slack = SlackContextProvider(model=model, write=bool(destination))
    codebase = WorkspaceContextProvider(
        id="agno", root=Path(__file__).resolve().parents[3], model=model
    )
    web = WebContextProvider(backend=ParallelBackend(), model=model)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[*slack.get_tools(), *codebase.get_tools(), *web.get_tools()],
        instructions="""\
Use query_slack to identify two topics from the ten most recent messages.
For each topic, call query_agno to find related code. Cite the file path.
Use query_web only if there is no local match and say when this happens.
Use only public terms in web searches. Keep private names, messages and code out of queries.
""",
    )
    delivery = (
        f"Post the briefing to {destination} using update_slack."
        if destination
        else "Show the briefing here."
    )
    await agent.aprint_response(
        f"Prepare a short engineering briefing based on {channel}. "
        f"Give each topic a numbered entry and a discussion question. {delivery}",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
