"""Fork a team run at the user's question and request a shorter answer."""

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
        name="Weather Desk",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[weather],
        db=db,
        instructions="Delegate each weather request to the Weather Reporter.",
    )
    original = await team.arun(
        "What is the sample forecast for Paris?", session_id="forecast"
    )
    original.raise_for_status()
    for member in original.member_responses:
        member.raise_for_status()
    print("Original:", original.run_id, original.content)

    # Keep the question and discard the delegation and answer in the new branch.
    forked = await team.acontinue_run(
        run_id=original.run_id,
        session_id="forecast",
        fork=True,
        continue_from="last_user",
        input="Give me just the weather in one word.",
    )
    forked.raise_for_status()
    for member in forked.member_responses:
        member.raise_for_status()
    print("Fork:", forked.run_id, forked.content)
    print(
        "From:",
        forked.forked_from_run_id,
        "after message",
        forked.forked_from_message_index,
    )

    session = await team.aget_session(session_id="forecast")
    if not session:
        raise RuntimeError("Missing forecast session.")
    for run in session.runs or []:
        if not isinstance(run, TeamRunOutput):
            print("Member:", run.run_id, "parent:", run.parent_run_id)


if __name__ == "__main__":
    asyncio.run(main())
