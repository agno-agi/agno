"""Copy a weather conversation and ask a follow-up only in the new session."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.team import TeamRunOutput
from agno.team import Team


def get_weather(city: str) -> str:
    """Look up a fictional forecast."""
    return {"Paris": "Cloudy, 14 C", "Tokyo": "Sunny, 22 C"}.get(city, "Unknown city.")


async def main() -> None:
    from agno.models.openai import OpenAIResponses

    db = SqliteDb(db_url="sqlite:///:memory:")
    weather = Agent(
        id="weather",
        name="Weather Reporter",
        model="openai:gpt-6.1-terra",
        instructions="Call get_weather for the requested city and report the sample forecast.",
        tools=[get_weather],
        db=db,
    )
    team = Team(
        name="Travel Desk",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[weather],
        db=db,
        add_history_to_context=True,
        instructions="""\
Delegate new forecast requests to the Weather Reporter.
Compare earlier forecasts directly from the conversation.
""",
    )
    original = "weekend"
    for city in ("Paris", "Tokyo"):
        result = await team.arun(
            f"Give me the sample forecast for {city}.", session_id=original
        )
        result.raise_for_status()
        for member in result.member_responses:
            member.raise_for_status()
        print(city, result.content)

    branch = await team.afork_session(source_session_id=original)
    comparison = await team.arun(
        "Which of those two cities has the sunnier forecast?", session_id=branch
    )
    comparison.raise_for_status()
    for member in comparison.member_responses:
        member.raise_for_status()

    # Copy the branch again to distinguish the parent from each run's origin.
    copy = await team.afork_session(source_session_id=branch)
    for session_id in (original, branch, copy):
        session = await team.aget_session(session_id=session_id)
        if not session:
            raise RuntimeError("Missing travel session.")
        parent = (session.session_data or {}).get("forked_from_session_id")
        print("Session:", session_id, "parent:", parent)
        # A team session can also contain rows for the delegated member runs.
        for run in session.runs or []:
            if isinstance(run, TeamRunOutput):
                print(run.run_id, "copied from:", run.forked_from_session_id)
                print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
