"""Compare what a team saves with what its leader sees on the next turn."""

from argparse import ArgumentParser
from contextlib import closing
from os import getenv
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.team import Team


def compare(db: BaseDb, include_history: bool) -> None:
    # Keep the provider from continuing a previous response outside the team history.
    team = Team(
        name="Planetarium",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                name="Astronomer",
                model="openai:gpt-6.1-terra",
                instructions="Give one short fact about the requested planet.",
            )
        ],
        instructions="""\
Ask the astronomer for planet facts. Answer questions about our conversation yourself.
If you cannot see which planet we chose, say so instead of guessing.
""",
        db=db,
        add_history_to_context=include_history,
        num_history_runs=3,
    )
    session_id = uuid4().hex
    print("Include history:", include_history)
    for question in ("Tell me a fact about Neptune.", "Which planet did I choose?"):
        answer = team.run(question, session_id=session_id)
        answer.raise_for_status()
        print(answer.content)
    print("Saved messages:", len(team.get_chat_history(session_id=session_id)))


def compare_sessions(db: BaseDb) -> None:
    compare(db, include_history=False)
    compare(db, include_history=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--postgres", action="store_true", help="Save both sessions in TEAM_DB_URL."
    )
    args = parser.parse_args()

    if args.postgres:
        url = getenv("TEAM_DB_URL")
        if not url:
            parser.error("Set TEAM_DB_URL to a disposable PostgreSQL database.")
        from agno.db.postgres import PostgresDb

        with closing(PostgresDb(db_url=url, session_table="sessions")) as db:
            compare_sessions(db)
    else:
        with (
            TemporaryDirectory() as folder,
            closing(SqliteDb(db_file=f"{folder}/sessions.db")) as db,
        ):
            compare_sessions(db)
