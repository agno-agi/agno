"""Compare the token counts for two runs with their running session total."""

from argparse import ArgumentParser
from contextlib import closing
from os import getenv
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--postgres", action="store_true", help="Save the session to COOKBOOK_DB_URL."
    )
    args = parser.parse_args()

    db: BaseDb
    if args.postgres:
        db_url = getenv("COOKBOOK_DB_URL")
        if not db_url:
            raise SystemExit("Set COOKBOOK_DB_URL to a disposable PostgreSQL database.")
        from agno.db.postgres import PostgresDb

        db = PostgresDb(db_url=db_url, session_table="team_metrics_sessions")
    else:
        db = SqliteDb(db_url="sqlite:///:memory:")

    assistant = Agent(
        name="Guide",
        role="Answer geography questions in one sentence.",
        model="openai:gpt-6.1-terra",
    )
    with closing(db):
        session_id = f"capitals-{uuid4().hex}"
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[assistant],
            instructions="Ask Guide for the capital of each country.",
            add_history_to_context=True,
            store_member_responses=True,
            db=db,
        )

        print("Session:", session_id)
        for question in ("What is the capital of Japan?", "What about South Korea?"):
            result = team.run(question, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            if result.metrics:
                print("Leader tokens:", result.metrics.total_tokens)
            for member in result.member_responses or []:
                member.raise_for_status()
                if member.metrics:
                    print("Member tokens:", member.metrics.total_tokens)

            session = team.get_session_metrics(session_id=session_id)
            if session:
                print("Session tokens so far:", session.total_tokens)
