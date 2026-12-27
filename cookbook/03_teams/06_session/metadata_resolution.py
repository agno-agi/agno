"""See which metadata comes from the team, the saved session and each request."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.session.team import TeamSession
from agno.team import Team


async def main() -> None:
    db = InMemoryDb()
    team = Team(
        id="support",
        model="openai:gpt-6.1-terra",
        members=[Agent(name="Writer", model="openai:gpt-6.1-terra")],
        db=db,
        metadata={"tier": "free", "channel": "web"},
    )
    db.upsert_session(
        TeamSession(
            session_id="returning",
            team_id=team.id,
            metadata={"tier": "premium", "theme": "dark"},
        )
    )

    first = await team.arun("Suggest a welcome message.", session_id="new")
    first.raise_for_status()
    print("Team defaults:", first.metadata)

    returning = team.run("Suggest a welcome back message.", session_id="returning")
    returning.raise_for_status()
    print("Saved session:", returning.metadata)

    override = team.run(
        "Suggest a two-word greeting.",
        session_id="returning",
        metadata={"tier": "enterprise", "request_id": "request-42"},
    )
    override.raise_for_status()
    print("Request override:", override.metadata)


if __name__ == "__main__":
    asyncio.run(main())
