"""Regenerate the leader's summary and inspect the saved team and member runs."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.team import TeamRunOutput
from agno.team import Team


def get_weather(city: str) -> str:
    """Look up a fictional forecast."""
    return {"Paris": "Cloudy, 14 C", "Tokyo": "Sunny, 22 C"}.get(city, "Unknown city.")


def get_population(city: str) -> str:
    """Read a figure from a fictional population table."""
    return {"Paris": "2.1M", "Tokyo": "13.9M", "Lagos": "15.3M"}.get(
        city, "Unknown city."
    )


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
    population = Agent(
        id="population",
        name="Population Researcher",
        model="openai:gpt-6.1-terra",
        instructions="Call get_population for the requested city and report the sample figure.",
        tools=[get_population],
        db=db,
    )
    team = Team(
        name="City Desk",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[weather, population],
        db=db,
        instructions="""\
Ask the Weather Reporter and Population Researcher for their respective data.
Reuse any results already in the conversation. Summarize in one sentence.
""",
    )
    session_id = "city-brief"
    original = await team.arun(
        "Report the sample forecast and population for Paris.", session_id=session_id
    )
    original.raise_for_status()
    for member in original.member_responses:
        member.raise_for_status()
    print("Original:", original.run_id, original.content)
    print("Original member replies:", len(original.member_responses))

    revised = await team.acontinue_run(
        run_id=original.run_id,
        session_id=session_id,
        regenerate=True,
        additional_instructions="Use the existing results. Mention only the weather.",
    )
    revised.raise_for_status()
    for member in revised.member_responses:
        member.raise_for_status()
    print("Revision:", revised.run_id, revised.content)
    print("Regenerated from:", revised.regenerated_from)

    session = await team.aget_session(session_id=session_id)
    if not session:
        raise RuntimeError("Missing city brief session.")
    for run in session.runs or []:
        if isinstance(run, TeamRunOutput):
            print("Team:", run.run_id, run.status.value)
        else:
            print("Member:", run.agent_name, "parent:", run.parent_run_id)


if __name__ == "__main__":
    asyncio.run(main())
