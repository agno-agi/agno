"""Read the summary Agno saves after two messages about a travel plan."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.session.summary import SessionSummaryManager

if __name__ == "__main__":
    db = PostgresDb(db_url=environ["STORAGE_POSTGRES_URL"])

    session_id = uuid4().hex
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        session_summary_manager=SessionSummaryManager(),
    )
    for message in [
        "I am visiting Lisbon for three days.",
        "I like quiet walks and want to ride a tram.",
    ]:
        result = agent.run(message, session_id=session_id)
        result.raise_for_status()
        print(result.content)

    summary = agent.get_session_summary(session_id=session_id)
    if not summary:
        raise RuntimeError("No summary was saved. Check the summary model response.")
    print("Saved summary:", summary.summary)
