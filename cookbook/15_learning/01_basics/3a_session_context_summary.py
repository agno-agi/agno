"""Follow the running summary of an API design discussion."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine

db = SqliteDb(db_file="tmp/learning/01_3a_session_context_summary.db")

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    add_history_to_context=True,
    instructions="Be very concise. Give brief answers in 1-2 sentences.",
    learning=LearningMachine(session_context=True),
)


if __name__ == "__main__":
    user_id = "session@example.com"
    session_id = "api_design"

    agent.print_response(
        "I'm designing a REST API for a todo app. PUT or PATCH for updates?",
        user_id=user_id,
        session_id=session_id,
        stream=True,
    )
    agent.learning_machine.session_context_store.print(session_id=session_id)

    agent.print_response(
        "What URL structure for that endpoint?",
        user_id=user_id,
        session_id=session_id,
        stream=True,
    )
    agent.learning_machine.session_context_store.print(session_id=session_id)

    agent.print_response(
        "What did we decide?",
        user_id=user_id,
        session_id=session_id,
        stream=True,
    )
    agent.learning_machine.session_context_store.print(session_id=session_id)
