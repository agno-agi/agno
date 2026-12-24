"""Follow reasoning events and stream the final answer without losing the first chunk."""

import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.agent import (
    ReasoningCompletedEvent,
    ReasoningContentDeltaEvent,
    ReasoningStartedEvent,
    ReasoningStepEvent,
    RunContentEvent,
    RunErrorEvent,
)


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=OpenAIResponses(id="gpt-5.6-sol", reasoning_effort="high"),
    )
    events = agent.arun(
        "A workshop ends at 4 pm. Allow 15 minutes for questions and three "
        "25-minute exercises. When should the workshop start?",
        stream=True,
        stream_events=True,
    )
    updates = 0
    async for event in events:
        if isinstance(event, RunErrorEvent):
            raise SystemExit(event.content or "The request failed.")
        if isinstance(event, (ReasoningStartedEvent, ReasoningStepEvent)):
            print(event.event)
        elif isinstance(event, ReasoningContentDeltaEvent):
            updates += 1
        elif isinstance(event, ReasoningCompletedEvent):
            print(f"{event.event} (updates received: {updates})")
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()


if __name__ == "__main__":
    asyncio.run(main())
