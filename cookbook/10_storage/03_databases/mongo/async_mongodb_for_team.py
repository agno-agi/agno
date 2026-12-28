"""Save a structured team briefing in MongoDB and read the session back."""

import asyncio
from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.mongo import AsyncMongoDb
from agno.team import Team
from pydantic import BaseModel


class Article(BaseModel):
    title: str
    summary: str
    reference_links: list[str]


async def main() -> None:
    session_id = uuid4().hex
    db = AsyncMongoDb(db_url=environ["STORAGE_MONGO_URL"], db_name="cookbook_storage")
    try:
        reporter = Agent(
            name="Reporter",
            model="openai:gpt-6.1-terra",
            role="Summarize each supplied headline in one sentence.",
        )
        editor = Agent(
            name="Editor",
            model="openai:gpt-6.1-terra",
            role="Check each claim and link against the source notes.",
        )
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[reporter, editor],
            db=db,
            output_schema=Article,
            instructions="""\
Ask the reporter to draft a briefing from the notes.
Have the editor check the claims and links before returning the briefing.
""",
        )
        result = await team.arun(
            "Write a brief from these sample notes. The library adds Sunday hours "
            "(https://example.org/library). The pool opens a new lane "
            "(https://example.org/pool).",
            session_id=session_id,
        )
        result.raise_for_status()
        print(result.content.model_dump_json(indent=2))

        session = await db.get_session(
            session_id=session_id, session_type=SessionType.TEAM
        )
        if not session or not session.runs:
            raise RuntimeError("The team session has no saved runs.")
        print("Session:", session.session_id)
        print("Saved runs:", len(session.runs))
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
