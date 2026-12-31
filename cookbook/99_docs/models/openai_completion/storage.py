"""Ask a follow-up using Chat Completions and a PostgreSQL session."""

from contextlib import closing
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    url = getenv("COOKBOOK_DB_URL")
    if not url:
        raise SystemExit("Set COOKBOOK_DB_URL to a disposable PostgreSQL database.")

    from agno.db.postgres import PostgresDb
    from agno.tools.websearch import WebSearchTools

    with closing(PostgresDb(db_url=url, db_schema="chat_demo")) as db:
        agent = Agent(
            model="openai-chat:gpt-5.4-mini",
            db=db,
            add_history_to_context=True,
            tools=[WebSearchTools(enable_news=False)],
        )
        first = agent.run(
            "Find Canada's latest official population estimate. Cite the date and source."
        )
        first.raise_for_status()
        print(first.content)

        follow_up = agent.run(
            "What is that country's national anthem called?",
            session_id=first.session_id,
        )
        follow_up.raise_for_status()
        print(follow_up.content)
        session = agent.get_session(session_id=first.session_id)
        if session and session.runs:
            print("Saved turns:", len(session.runs))
