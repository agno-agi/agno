"""Follow up on a search using chat history stored in PostgreSQL."""

from contextlib import closing
from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.postgres import PostgresDb
    from agno.models.google import Gemini
    from agno.tools.websearch import WebSearchTools

    with closing(
        PostgresDb(db_url=environ["COOKBOOK_DB_URL"], db_schema="gemini_demo")
    ) as db:
        agent = Agent(
            model=Gemini(id="gemini-3.7-flash"),
            db=db,
            add_history_to_context=True,
            tools=[WebSearchTools()],
        )

        first = agent.run(
            "Find Canada's latest population estimate and cite the source and date."
        )
        first.raise_for_status()
        print(first.content)

        follow_up = agent.run(
            "What is the name of that country's national anthem?",
            session_id=first.session_id,
        )
        follow_up.raise_for_status()
        print(follow_up.content)

        session = agent.get_session(session_id=first.session_id)
        if session and session.runs:
            print(f"Saved turns: {len(session.runs)}")
