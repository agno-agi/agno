"""Stop a streaming agent after a few words and read the saved response."""

import os
from argparse import ArgumentParser
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunCancelledEvent, RunContentEvent, RunErrorEvent, RunOutput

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
        db = SqliteDb(db_file="tmp/agent_cancellation.db")

    agent = Agent(model="openai:gpt-6.1-terra", db=db)
    characters = 0
    requested = False
    for event in agent.run(
        "Tell a three-paragraph story about a dragon learning to code.",
        session_id=session_id,
        run_id=run_id,
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunContentEvent) and isinstance(event.content, str):
            print(event.content, end="", flush=True)
            characters += len(event.content)
            if characters >= 60 and not requested:
                requested = True
                agent.cancel_run(run_id)
        elif isinstance(event, RunCancelledEvent):
            print("\nCancellation took effect.")
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)

    # Drain the stream before reading the final stored status.
    session = agent.get_session(session_id=session_id)
    saved = session.get_run(run_id) if session else None
    if not isinstance(saved, RunOutput):
        raise SystemExit("No saved run found.")
    print("\nSaved run:", run_id, saved.status.value)
    print("Saved messages:", len(saved.messages or []))
    print("Saved text:", saved.content)
