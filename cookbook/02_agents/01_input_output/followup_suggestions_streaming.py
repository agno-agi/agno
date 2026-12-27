"""Stream an answer, then display the follow-up suggestions as they arrive."""

import asyncio

from agno.agent import Agent
from agno.run.agent import FollowupsCompletedEvent, RunContentEvent, RunErrorEvent


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        followups=True,
        num_followups=3,
        followup_model="openai:gpt-5-mini",
    )
    suggestions = []
    async for event in agent.arun(
        "What makes Acadia National Park distinctive?",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, FollowupsCompletedEvent):
            suggestions = event.followups or []
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "The request failed.")

    if not suggestions:
        raise RuntimeError("The run returned no follow-up suggestions.")
    print("\n\nSuggested questions")
    for number, question in enumerate(suggestions, 1):
        print(f"{number}. {question}")


if __name__ == "__main__":
    asyncio.run(main())
