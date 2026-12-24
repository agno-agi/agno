"""Recall a travel plan across two calls and read its session from SurrealDB."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.surrealdb import SurrealDb
from agno.models.anthropic import Claude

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

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"), db=db, add_history_to_context=True
    )

    first = agent.run(
        "I want to explore Lisbon by tram. Suggest a neighborhood.",
        session_id=session_id,
    )
    first.raise_for_status()
    print(first.content)

    reply = agent.run("What city and transport did I choose?", session_id=session_id)
    reply.raise_for_status()
    print(reply.content)

    session = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if not session or not session.runs:
        raise RuntimeError("The agent session has no saved runs.")
    print("Session:", session.session_id)
    print("Saved runs:", len(session.runs))
