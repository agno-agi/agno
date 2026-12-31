"""Stop a team during a member’s answer and inspect both saved runs."""

import os
from argparse import ArgumentParser
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunContentEvent, RunErrorEvent, RunOutput
from agno.run.team import RunErrorEvent as TeamRunErrorEvent
from agno.run.team import TeamRunOutput
from agno.team import Team
from agno.team.mode import TeamMode

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="Use COOKBOOK_DB_URL.")
    args = parser.parse_args()
    db: BaseDb
    if args.postgres:
        url = os.getenv("COOKBOOK_DB_URL")
        if not url:
            raise SystemExit("Set COOKBOOK_DB_URL to a disposable PostgreSQL database.")
        from agno.db.postgres import PostgresDb

        db = PostgresDb(db_url=url)
    else:
        db = SqliteDb(db_file="tmp/member_cancellation.db")

    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Explain the history of artificial intelligence.",
    )
    team = Team(
        mode=TeamMode.route,
        model="openai:gpt-6.1-terra",
        members=[researcher],
        db=db,
        show_members_responses=True,
    )

    session_id = str(uuid4())
    run_id = str(uuid4())
    characters = 0
    requested = False
    for event in team.run(
        "Explain five milestones in AI history. Write a paragraph for each.",
        session_id=session_id,
        run_id=run_id,
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, (RunErrorEvent, TeamRunErrorEvent)):
            raise RuntimeError(event.content)
        # Count only the member's text. Route mode can also echo it as team text.
        if (
            isinstance(event, RunContentEvent)
            and event.parent_run_id == run_id
            and isinstance(event.content, str)
        ):
            print(event.content, end="", flush=True)
            characters += len(event.content)
            if characters >= 60 and not requested:
                requested = True
                team.cancel_run(run_id)
                print("\nRequested cancellation of the parent team.")

    # Let the stream finish so the database has both statuses.
    session = team.get_session(session_id=session_id)
    saved = session.get_run(run_id) if session else None
    if not session or not isinstance(saved, TeamRunOutput):
        raise SystemExit("No saved team run found.")
    print("\nTeam:", saved.run_id, saved.status.value, saved.content)
    print("Team messages:", len(saved.messages or []))
    members = [
        run
        for run in session.runs or []
        if isinstance(run, RunOutput) and run.parent_run_id == run_id
    ]
    if not members:
        print("The team did not delegate.")
    for member in members:
        print("Member:", member.run_id, member.status.value, member.content)
        print("Parent:", member.parent_run_id, "Messages:", len(member.messages or []))
        if saved.content != member.content:
            print("The stored team and member text differ.")
