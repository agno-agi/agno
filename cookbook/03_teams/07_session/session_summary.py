"""Read a team's saved summary after each turn, synchronously or asynchronously."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses
from agno.session.summary import SessionSummaryManager
from agno.team import Team


def show_summary(summary):
    if not summary:
        raise RuntimeError("The team did not save a summary.")
    print("Trip summary:", summary.summary)


async def plan_trip(team: Team, questions: tuple[str, ...]):
    for question in questions:
        response = await team.arun(question)
        response.raise_for_status()
        print(response.content)
        show_summary(await team.aget_session_summary())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    options = parser.parse_args()
    guide = Agent(
        name="Guide",
        id="guide",
        model="openai:gpt-6.1-terra",
        role="Suggest one activity that fits the traveler's preferences.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        session_id="trip",
        members=[guide],
        enable_session_summaries=True,
        add_session_summary_to_context=True,
        session_summary_manager=SessionSummaryManager(
            model=OpenAIResponses(id="gpt-6.1-terra")
        ),
        instructions="Ask Guide for an activity and share any relevant preferences from the summary.",
    )
    questions = ("I like quiet parks in Tokyo.", "What else would I enjoy nearby?")
    if options.use_async:
        asyncio.run(plan_trip(team, questions))
    else:
        for question in questions:
            response = team.run(question)
            response.raise_for_status()
            print(response.content)
            show_summary(team.get_session_summary())
