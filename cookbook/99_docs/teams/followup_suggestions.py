"""Compare follow-up suggestions on a completed team run and an async stream."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.run.team import FollowupsCompletedEvent, RunContentEvent, RunErrorEvent
from agno.team import Team


async def stream_answer(team: Team, question: str) -> list[str]:
    suggestions = []
    async for event in team.arun(question, stream=True, stream_events=True):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, FollowupsCompletedEvent):
            suggestions = event.followups or []
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "The team run failed.")
    print()
    return suggestions


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Read suggestions from events."
    )
    args = parser.parse_args()
    researcher = Agent(
        id="researcher",
        name="Researcher",
        role="Explain science concepts in everyday language.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher],
        instructions="Ask Researcher for an analogy and use it in your answer.",
        followups=True,
        num_followups=3,
        followup_model="openai:gpt-5-mini",
    )
    question = "How does a solar panel turn sunlight into electricity?"
    if args.stream:
        suggestions = asyncio.run(stream_answer(team, question))
    else:
        result = team.run(question)
        result.raise_for_status()
        print(result.content)
        suggestions = result.followups or []

    if not suggestions:
        print("No suggestions were returned.")
    for number, suggestion in enumerate(suggestions, 1):
        print(f"{number}. {suggestion}")
