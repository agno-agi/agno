"""Reopen a local SQLite session and answer a follow-up from its saved history."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        db_file = f"{folder}/history.db"
        with closing(SqliteDb(db_file=db_file)) as db:
            planner = Agent(model="openai:gpt-6.1-terra", db=db, session_id="day-trip")
            first = planner.run(
                "We are meeting at the Ottawa train station at noon. Suggest a nearby activity."
            )
            first.raise_for_status()
            print(first.content)

        # A new connection and agent can recover the session by its ID.
        with closing(SqliteDb(db_file=db_file)) as reopened:
            guide = Agent(
                model="openai:gpt-6.1-terra",
                db=reopened,
                session_id="day-trip",
                add_history_to_context=True,
            )
            print("Restored messages", len(guide.get_chat_history()))
            follow_up = guide.run("Where and when are we meeting?")
            follow_up.raise_for_status()
            print(follow_up.content)
