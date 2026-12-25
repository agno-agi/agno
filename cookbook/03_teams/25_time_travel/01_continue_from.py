"""Continue a completed team run from three different message boundaries."""

import asyncio
from typing import Literal

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.team import TeamRunOutput
from agno.team import Team


def get_population(city: str) -> str:
    """Read a figure from a fictional population table."""
    return {"Paris": "2.1M", "Tokyo": "13.9M", "Lagos": "15.3M"}.get(
        city, "Unknown city."
    )


async def main() -> None:
    from agno.models.openai import OpenAIResponses

    db = SqliteDb(db_url="sqlite:///:memory:")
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
        # Replay just the selected messages from SQLite.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[population],
        db=db,
        checkpoint="tool-batch",
        instructions="""\
Delegate each new city's lookup to the Population Researcher.
Use any figures already in the conversation without repeating the lookup.
""",
    )

    original = await team.arun(
        "Give me the sample population for Paris.", session_id="cities"
    )
    original.raise_for_status()
    for member in original.member_responses:
        member.raise_for_status()
    print("Original:", original.run_id, original.content)

    after_result = None
    for index, message in enumerate(original.messages or [], start=1):
        print(index, message.role, str(message.content or "")[:60])
        if message.role == "tool":
            after_result = index
    if after_result is None:
        raise RuntimeError("The leader did not get a delegated result to replay.")

    options: list[tuple[int | Literal["end", "last_user"], str]] = [
        ("end", "Compare that number with Lagos."),
        ("last_user", "Look up Tokyo instead."),
        (after_result, "Report just the figure for Paris."),
    ]
    for boundary, question in options:
        branch = await team.acontinue_run(
            run_id=original.run_id,
            session_id="cities",
            continue_from=boundary,
            input=question,
        )
        branch.raise_for_status()
        for member in branch.member_responses:
            member.raise_for_status()
        print(boundary, branch.run_id, "from", branch.forked_from_run_id)
        print("Retained messages:", branch.forked_from_message_index)
        print(branch.content)

    session = await team.aget_session(session_id="cities")
    if not session:
        raise RuntimeError("Missing city session.")
    print("Team runs:", sum(isinstance(r, TeamRunOutput) for r in session.runs or []))


if __name__ == "__main__":
    asyncio.run(main())
