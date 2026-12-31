"""Compare summary input limits on identical conversations in separate sessions."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.session.summary import SessionSummaryManager

if __name__ == "__main__":
    db = PostgresDb(db_url=environ["STORAGE_POSTGRES_URL"])

    # Keep earlier summaries out of both prompts so the message counts are comparable.
    by_runs = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        add_session_summary_to_context=False,
        session_summary_manager=SessionSummaryManager(last_n_runs=1),
    )
    by_messages = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        add_session_summary_to_context=False,
        session_summary_manager=SessionSummaryManager(conversation_limit=3),
    )
    for label, agent in [("Last run", by_runs), ("Last three messages", by_messages)]:
        session_id = uuid4().hex
        for message in ["The project is called Atlas.", "The release date is 10 May."]:
            response = agent.run(message, session_id=session_id)
            response.raise_for_status()

        saved = agent.get_session(session_id=session_id)
        summary = agent.get_session_summary(session_id=session_id)
        if not saved or not summary:
            raise RuntimeError("Expected a saved conversation and summary.")
        limits = agent.session_summary_manager
        selected = saved.get_messages(
            last_n_runs=limits.last_n_runs, limit=limits.conversation_limit
        )
        print(label)
        print("Messages selected:", len(selected), "of", len(saved.get_messages()))
        print("Saved summary:", summary.summary)
