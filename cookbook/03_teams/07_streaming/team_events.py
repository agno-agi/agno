"""Distinguish team delegation from member tool events in an async stream."""

import asyncio

from agno.agent import Agent
from agno.run.agent import ToolCallCompletedEvent as MemberToolCompleted
from agno.run.agent import ToolCallStartedEvent as MemberToolStarted
from agno.run.team import (
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
    RunStartedEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)
from agno.team import Team, TeamMode
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools

news = Agent(
    name="News reader",
    id="news",
    model="openai:gpt-6.1-terra",
    role="Inspect the top five Hacker News stories for a mention of the company.",
    tools=[HackerNewsTools(enable_get_user_details=False)],
)
web = Agent(
    name="Web researcher",
    id="web",
    model="openai:gpt-6.1-terra",
    role="Use web search to identify an official source about this company.",
    tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
)

team = Team(
    mode=TeamMode.coordinate,
    model="openai:gpt-6.1-terra",
    members=[news, web],
    instructions="""\
Delegate to both members. Ask for the website URL and any relevant headlines.
Distinguish information from the website from what the headlines show.
""",
    show_members_responses=True,
)


async def main() -> None:
    async for event in team.arun(
        "What does Agno build? Look for its website and check the top five Hacker "
        "News stories for mentions.",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, (RunStartedEvent, RunCompletedEvent)):
            print(f"\n{event.event}")
        elif (
            isinstance(event, (ToolCallStartedEvent, ToolCallCompletedEvent))
            and event.tool
        ):
            print(f"{event.event} {event.tool.tool_name}")
        elif isinstance(event, (MemberToolStarted, MemberToolCompleted)) and event.tool:
            print(f"  {event.agent_id} {event.event} {event.tool.tool_name}")
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)


if __name__ == "__main__":
    asyncio.run(main())
