"""Continue a research conversation after restarting Python."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses


def build_storage_agent() -> Agent:
    return Agent(
        name="Agent with Storage",
        # Replay messages from SQLite instead of chaining provider response IDs.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=SqliteDb(
            id="quickstart-storage-db", db_file="tmp/quickstart/openai/storage.db"
        ),
        add_history_to_context=True,
    )


if __name__ == "__main__":
    agent = build_storage_agent()
    session_id = "research-notes"

    if agent.get_session(session_id=session_id) is None:
        note = agent.run(
            "I am comparing AAPL and MSFT. My first question is about revenue growth.",
            session_id=session_id,
        )
        note.raise_for_status()
        print("Started a new research session.")
    else:
        print("Resumed the saved research session.")

    answer = agent.run(
        "Which two companies am I comparing and what is my first question?",
        session_id=session_id,
    )
    answer.raise_for_status()
    print(answer.content)
