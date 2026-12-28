"""Run this twice to append a new space fact to the same PostgreSQL team session."""

from os import environ

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.postgres import PostgresDb
from agno.team import Team

if __name__ == "__main__":
    db = PostgresDb(db_url=environ["STORAGE_POSTGRES_URL"])

    session_id = environ.get("STORAGE_SESSION_ID", "cookbook-space-facts")
    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Explain space science in plain English.",
    )
    space_team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher],
        db=db,
        add_history_to_context=True,
    )

    result = space_team.run(
        "Share one space fact that we have not discussed yet.", session_id=session_id
    )
    result.raise_for_status()
    print(result.content)

    saved = db.get_session(session_id=session_id, session_type=SessionType.TEAM)
    if not saved or not saved.runs:
        raise RuntimeError("The team session was not saved.")
    print("Team runs in this session:", len(saved.runs))
