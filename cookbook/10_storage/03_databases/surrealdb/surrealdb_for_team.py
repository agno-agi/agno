"""Save a structured team briefing in SurrealDB and read the session back."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.surrealdb import SurrealDb
from agno.models.anthropic import Claude
from agno.team import Team
from pydantic import BaseModel


class Article(BaseModel):
    title: str
    summary: str
    reference_links: list[str]


if __name__ == "__main__":
    session_id = uuid4().hex
    db = SurrealDb(
        client=None,
        db_url=environ["STORAGE_SURREAL_URL"],
        db_creds={
            "username": environ["STORAGE_SURREAL_USER"],
            "password": environ["STORAGE_SURREAL_PASSWORD"],
        },
        db_ns="cookbook",
        db_db="storage",
    )

    reporter = Agent(
        name="Reporter",
        model=Claude(id="claude-sonnet-4-6"),
        role="Summarize each supplied headline in one sentence.",
    )
    editor = Agent(
        name="Editor",
        model=Claude(id="claude-sonnet-4-6"),
        role="Check each claim and link against the source notes.",
    )
    team = Team(
        model=Claude(id="claude-sonnet-4-6"),
        members=[reporter, editor],
        db=db,
        output_schema=Article,
        instructions="""\
Ask the reporter to draft a briefing from the notes.
Have the editor check the claims and links before returning the briefing.
""",
    )
    result = team.run(
        "Write a brief from these sample notes. The library adds Sunday hours "
        "(https://example.org/library). The pool opens a new lane "
        "(https://example.org/pool).",
        session_id=session_id,
    )
    result.raise_for_status()
    print(result.content.model_dump_json(indent=2))

    session = db.get_session(session_id=session_id, session_type=SessionType.TEAM)
    if not session or not session.runs:
        raise RuntimeError("The team session has no saved runs.")
    print("Session:", session.session_id)
    print("Saved runs:", len(session.runs))
