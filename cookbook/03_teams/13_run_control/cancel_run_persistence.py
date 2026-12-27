"""Stop a streaming team after a few words and read the saved response."""

import os
from argparse import ArgumentParser
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.run.team import (
    RunCancelledEvent,
    RunContentEvent,
    RunErrorEvent,
    TeamRunOutput,
)
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--postgres",
        action="store_true",
        help="Save to COOKBOOK_DB_URL instead of SQLite.",
    )
    args = parser.parse_args()
    session_id = str(uuid4())
    run_id = str(uuid4())
    db: BaseDb
    if args.postgres:
        url = os.getenv("COOKBOOK_DB_URL")
        if not url:
            raise SystemExit("Set COOKBOOK_DB_URL to a disposable PostgreSQL database.")
        from agno.db.postgres import PostgresDb

        db = PostgresDb(db_url=url)
    else:
        db = SqliteDb(db_file="tmp/team_cancellation.db")

    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Suggest a milestone in the history of AI and why it mattered.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher],
        instructions="Ask the researcher for a milestone and write a short essay about it.",
        db=db,
    )
    characters = 0
    requested = False
    for event in team.run(
        "How did the field of artificial intelligence get started?",
        session_id=session_id,
        run_id=run_id,
        stream=True,
        stream_events=True,
    ):
        # Member runs have their own IDs. Only count the leader’s answer.
        if event.run_id != run_id:
            continue
        if isinstance(event, RunContentEvent) and isinstance(event.content, str):
            print(event.content, end="", flush=True)
            characters += len(event.content)
            if characters >= 60 and not requested:
                requested = True
                team.cancel_run(run_id)
        elif isinstance(event, RunCancelledEvent):
            print("\nCancellation took effect.")
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)

    # Drain the stream before reading the final stored status.
    session = team.get_session(session_id=session_id)
    saved = session.get_run(run_id) if session else None
    if not isinstance(saved, TeamRunOutput):
        raise SystemExit("No saved run found.")
    print("\nSaved run:", run_id, saved.status.value)
    print("Saved messages:", len(saved.messages or []))
    print("Saved text:", saved.content)
